"""Session-only Wi-Fi warning signals. Never transmit frames or change radio mode."""
from collections import Counter, deque
import os
import re
import shutil
import subprocess
from threading import Event, Lock, RLock, Thread
import time

MAC = re.compile(r"^(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}$")
ENV = {"LC_ALL": "C.UTF-8", "LANGUAGE": "C", "NO_COLOR": "1"}


def bssid(value):
    if (not MAC.fullmatch(value) or int(value[:2], 16) & 1
            or value == "00:00:00:00:00:00"):
        raise ValueError("Expected a unicast Wi-Fi BSSID such as 00:11:22:33:44:55")
    return value.upper()


def fields(line):
    parts, cell, escaped = [], [], False
    for c in line:
        if escaped:
            cell.append(c)
            escaped = False
        elif c == "\\":
            escaped = True
        elif c == ":":
            parts.append("".join(cell))
            cell.clear()
        else:
            cell.append(c)
    parts.append("".join(cell))
    return parts


def cached_aps(output):
    rows = []
    for line in output.splitlines():
        parts = fields(line)
        if len(parts) != 6:
            continue
        used, ssid, mac, security, channel, level = parts
        try:
            key = bssid(mac)
        except ValueError:
            continue
        if not ssid or ssid == "--" or len(ssid) > 128 or not ssid.isprintable() or "\ufffd" in ssid:
            continue
        rows.append({"active": used.strip() == "*", "ssid": ssid, "bssid": key,
                     "security": " ".join(security.upper().split())[:80] if security.strip() not in ("", "--") else "Open",
                     "channel": channel[:6], "signal": level[:4]})
    return rows


def iw_kind(line, interface):
    # Reject lines for other interfaces, locally requested disconnects and generic noise.
    match = re.match(r"^" + re.escape(interface) + r"(?: \(phy #\d+\))?:\s*(.*)$", line.strip())
    if not match:
        return None
    message = match.group(1).lower()
    if "local request" in message or "locally generated" in message:
        return None
    key = re.match(r"^(?:unprotected )?(deauth(?:entication)?|disassoc(?:iation)?|disconnected)\b", message)
    if not key:
        return None
    return "deauth" if key[1].startswith("deauth") else "disassoc" if key[1].startswith("disassoc") else "disconnect"


def check_security(before, after):
    if before == after:
        return ""
    if before != "Open" and after == "Open":
        return "Protected network name now advertised without security"
    if "WPA" in before and "WEP" in after and "WPA" not in after:
        return "Weaker advertised security"
    if "802.1X" in before and "802.1X" not in after:
        return "Enterprise authentication missing"
    if "WPA3" in before and "WPA3" not in after:
        return "WPA3 no longer advertised"
    return "Different advertised security"


class Signals:
    def __init__(self, trusted=(), monitor=None, target=None):
        self.trusted = frozenset(bssid(mac) for mac in trusted)
        self.monitor = monitor
        self.target = bssid(target) if target else None
        self.started = int(time.time())
        self.lock = RLock()
        self.base = None
        self.ap_rows = []
        self.alerts = deque(maxlen=60)
        self.status = {"cache": "Starting", "client": "Starting",
                       "radio": "Starting" if monitor else "Not configured"}
        self.totals = Counter()
        self.windows = {}
        self.buckets = {}
        self.recent = {}
        self.last_poll = None
        self.connected = None
        self.active_flags = 0

    def source(self, name, message):
        with self.lock:
            self.status[name] = message

    def alert(self, code, key, title, message, when, severity="review", cooldown=120):
        ident = (code, key)
        if when - self.recent.get(ident, -1e12) < cooldown:
            return
        if len(self.recent) >= 256:
            self.recent.pop(next(iter(self.recent)))
        self.recent[ident] = when
        self.alerts.appendleft({"time": int(when), "code": code, "severity": severity,
                                "title": title, "detail": message})

    def observe(self, rows, now):
        with self.lock:
            self.last_poll = int(now)
            current = next((a for a in rows if a["active"]), None)
            self.connected = current
            self.ap_rows = []
            self.active_flags = 0
            if not self.base:
                if not current:
                    self.status["cache"] = "Waiting for a named Wi-Fi connection"
                    return
                self.base = current.copy()
                if self.trusted and current["bssid"] not in self.trusted:
                    self.base["security"] = None
            base = self.base
            anchors = self.trusted or {base["bssid"]}
            if not current:
                self.status["cache"] = "Disconnected · watching cached network"
            elif current["ssid"] != base["ssid"]:
                self.status["cache"] = "Network changed · restart watch to switch"
            else:
                self.status["cache"] = "Reading NetworkManager cache"
            matches = [a for a in rows if a["ssid"] == base["ssid"]]
            if base["security"] is None:
                known = next((a for a in matches if a["bssid"] in anchors), None)
                if known:
                    base.update(bssid=known["bssid"], security=known["security"])
            for a in sorted(matches, key=lambda x: not x["active"])[:64]:
                mac = a["bssid"]
                unfamiliar = mac not in anchors
                warning = check_security(base["security"], a["security"]) if base["security"] else ""
                if warning or unfamiliar:
                    self.active_flags += 1
                    msg = warning or "Same network name with a different access point"
                    severity = "high" if warning and a["security"] == "Open" else "review"
                    if unfamiliar and not warning and a["active"]:
                        msg = "Connected to an unfamiliar access point"
                    details = f"{msg}. {mac} · {a['security']} · channel {a['channel'] or '?'}."
                    code = "SECURITY_CHANGE" if warning else "NEW_ACCESS_POINT"
                    self.alert(code, (mac, a["security"], a["active"]), "Possible evil twin" if warning else "Check access point", details, now, severity, 600)
                label = warning or ("Unfamiliar" if unfamiliar else "Trusted list" if self.trusted else "Session reference")
                self.ap_rows.append({**a, "label": label, "flag": bool(warning or unfamiliar)})

    def unavailable(self, message):
        with self.lock:
            self.status["cache"] = message
            self.ap_rows = []
            self.active_flags = 0
            self.connected = None

    def event(self, source, kind, now):
        if source not in ("client", "radio") or kind not in ("deauth", "disassoc", "disconnect"):
            return
        with self.lock:
            key = source + "_" + kind
            self.totals[key] += 1
            second = int(now)
            self.buckets.setdefault(second, Counter())[key] += 1
            if len(self.buckets) > 150:
                self.buckets = {k:v for k,v in self.buckets.items() if second-120 < k <= second}
            queue = self.windows.setdefault(key, deque(maxlen=500))
            window, threshold = (10, 12) if source == "radio" else (30, 3)
            queue.append(now)
            while queue and queue[0] <= now-window:
                queue.popleft()
            if len(queue) >= threshold:
                label = {"deauth":"Deauthentication burst", "disassoc":"Disassociation burst",
                         "disconnect":"Connection repeatedly lost"}[kind]
                desc = "driver events on this interface" if source == "client" else f"frames for {self.target}"
                self.alert(key.upper(), key, label, f"{len(queue)} {desc} in {window} seconds. Check AP logs and signal quality.", now,
                           "high" if kind == "deauth" else "review", 60)

    def snapshot(self, now=None):
        end = int(time.time() if now is None else now)
        with self.lock:
            history = []
            for sec in range(end-59, end+1):
                row = self.buckets.get(sec, {})
                history.append([sec, row.get("client_deauth",0), row.get("radio_deauth",0)])
            return {"enabled":True, "started":self.started, "baseline":dict(self.base) if self.base else None,
                    "connected": self.connected, "pinned":bool(self.trusted),
                    "access_points":list(self.ap_rows), "flags":self.active_flags,
                    "status":dict(self.status), "totals":dict(self.totals), "history": history,
                    "alerts":list(self.alerts), "poll":self.last_poll, "target":self.target}


class Watch:
    """One read-only collector set per local dashboard, independent of browser polling."""
    def __init__(self, interface, trusted=(), monitor=None, target=None):
        self.interface = interface
        self.config = tuple(trusted), monitor, target
        self.lock = Lock()
        self.session = None
        self.children = set()
        self.process_lock = Lock()
        self.workers = []

    def snapshot(self):
        with self.lock:
            return self.session.snapshot() if self.session else {"enabled":False}

    def start(self):
        with self.lock:
            if self.session:
                return
            if not self.interface:
                raise ValueError("Select the Wi-Fi interface with -i before starting the watch.")
            state = self.session = Signals(*self.config)
            self.stop = Event()
            self.workers = []
            jobs = [(self.poll, (state,self.stop)), (self.listen, (state,self.stop,"client"))]
            if state.monitor:
                jobs.append((self.listen, (state,self.stop,"radio")))
            for fn, args in jobs:
                worker = Thread(target=fn,args=args,daemon=True)
                self.workers.append(worker)
                worker.start()

    def close(self):
        with self.lock:
            if not self.session:
                return
            self.stop.set()
            with self.process_lock:
                for child in self.children:
                    if child.poll() is None:
                        child.terminate()
            for worker in self.workers:
                worker.join(timeout=1)
            self.session = None

    def poll(self, state, stop):
        binary = shutil.which("nmcli")
        if not binary:
            state.unavailable("nmcli unavailable · install network-manager")
            return
        command = [binary, "-t", "-e", "yes", "-c", "no", "-f", "IN-USE,SSID,BSSID,SECURITY,CHAN,SIGNAL",
                   "device", "wifi", "list", "ifname", self.interface, "--rescan", "no"]
        while not stop.is_set():
            try:
                out = subprocess.run(command, capture_output=True, timeout=5, env={**os.environ, **ENV})
                if out.returncode:
                    state.unavailable("NetworkManager cannot read this Wi-Fi interface")
                else:
                    state.observe(cached_aps(out.stdout.decode("utf-8","replace")), time.time())
            except (OSError, subprocess.TimeoutExpired):
                state.unavailable("Wi-Fi cache read failed · retrying")
            if stop.wait(8):
                break

    def listen(self, state, stop, source):
        binary = shutil.which("iw")
        if not binary:
            state.source(source,"iw unavailable · install iw")
            return
        iface = self.interface if source == "client" else state.monitor
        env = {**os.environ, **ENV}
        try:
            check = subprocess.run([binary,"dev",iface,"info"],capture_output=True,timeout=4,env=env)
            if check.returncode or b"type " not in check.stdout:
                state.source(source,"Wi-Fi interface unavailable to iw")
                return
            if source == "client":
                command = [binary,"event"]
                if shutil.which("stdbuf"):
                    command = [shutil.which("stdbuf"),"-oL"] + command
            else:
                if b"type monitor" not in check.stdout:
                    state.source(source,"Selected radio is not in monitor mode")
                    return
                tshark = shutil.which("tshark")
                if not tshark:
                    state.source(source,"TShark unavailable")
                    return
                # Only scoped management frames are accepted. No client addresses or bodies leave TShark.
                capture = f"wlan addr3 {state.target} and (wlan subtype deauth or wlan subtype disassoc)"
                command = [tshark, "-n", "-l", "-i", iface, "-f", capture, "-T", "fields",
                           "-e", "wlan.fc.type_subtype"]
            with self.process_lock:
                if stop.is_set():
                    return
                child = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                         stderr=subprocess.DEVNULL, env=env)
                self.children.add(child)
            try:
                state.source(source,"Listening to driver events" if source == "client" else "Listening on " + iface)
                for raw in child.stdout:
                    if stop.is_set():
                        break
                    line = raw.decode("utf-8","replace").strip()
                    if source == "client":
                        kind = iw_kind(line, self.interface)
                    else:
                        try:
                            kind = {12:"deauth", 10:"disassoc"}.get(int(line,0))
                        except ValueError:
                            continue
                    if kind:
                        state.event(source, kind, time.time())
                if not stop.is_set():
                    state.source(source, "Listener stopped · check interface and permissions")
            finally:
                child.stdout.close()
                if child.poll() is None:
                    child.terminate()
                try:
                    child.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()
                with self.process_lock:
                    self.children.discard(child)
        except (OSError, subprocess.TimeoutExpired):
            state.source(source,"Listener unavailable · check permissions and adapter")
