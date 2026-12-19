"""Linux counters for one interface and optional, inventory-limited IPv4 accounting."""
from collections import deque
import ipaddress
import os
from pathlib import Path
import pwd
import socket
import threading
import time


def counters(path=Path("/proc/net/dev")):
    result = {}
    for line in path.read_text().splitlines()[2:]:
        if ":" not in line:
            continue
        name, fields = line.rsplit(":", 1)
        cols = fields.split()
        if len(cols) < 16:
            continue
        try:
            result[name.strip()] = tuple(int(cols[i]) for i in (0, 8, 1, 9, 2, 10, 3, 11))
        except ValueError:
            continue
    return result


def default_interface(names, route=Path("/proc/net/route")):
    routes = []
    try:
        for line in route.read_text().splitlines()[1:]:
            fields = line.split()
            if len(fields) > 7 and fields[1] == "00000000" and fields[0] in names:
                routes.append((int(fields[6]), fields[0]))
    except (ValueError, OSError):
        pass
    return min(routes)[1] if routes else next((n for n in names if n != "lo"), None)


def open_counter(interface):
    if not hasattr(socket, "AF_PACKET"):
        raise OSError("Device counters require Linux")
    # Protocol zero prevents reception until bound to the selected interface.
    sock = socket.socket(socket.AF_PACKET, socket.SOCK_DGRAM, 0)
    try:
        sock.bind((interface, 0x0800))
        sock.settimeout(0.5)
        return sock
    except Exception:
        sock.close()
        raise


def drop_sudo():
    """When launched via sudo, run the HTTP service as the invoking account."""
    if os.geteuid() != 0:
        return
    uid = int(os.environ.get("SUDO_UID", "0"))
    if uid == 0:
        raise ValueError("Start as a regular user. For device counters, use sudo from that account.")
    user = pwd.getpwuid(uid)
    os.setgroups([])
    os.setgid(user.pw_gid)
    os.setuid(uid)
    os.environ["HOME"] = user.pw_dir
    os.environ.pop("XDG_CONFIG_HOME", None)


class Usage:
    def __init__(self, interface, reader=counters, sock=None):
        self.interface = interface
        self.reader = reader
        self.sock = sock
        self.lock = threading.RLock()
        self.stop = threading.Event()
        self.threads = []
        self.series = deque(maxlen=300)
        self.devices = {}
        self.last = None
        self.total = [0] * 8
        self.error = ""
        self.device_status = "observing" if sock is not None else "off"
        self.resets = 0
        self.started = int(time.time())

    def set_hosts(self, hosts, scope):
        try:
            net = ipaddress.IPv4Network(scope, strict=False)
        except (ValueError, TypeError):
            net = None
        with self.lock:
            current = {}
            for host in hosts:
                try:
                    ip = ipaddress.IPv4Address(host["ip"])
                except (KeyError, ValueError, TypeError):
                    continue
                if net is None or ip not in net or ip.is_multicast or ip.is_unspecified:
                    continue
                key = ip.packed
                identity = (scope, host.get("mac") or host.get("hostname") or "")
                old = self.devices.get(key)
                if old and old["id"] == identity:
                    current[key] = old
                else:
                    current[key] = {"id": identity, "rx": 0, "tx": 0, "before": None,
                                    "history": deque(maxlen=60), "seen": None}
            self.devices = current

    def record(self, header, size, when):
        # SOCK_DGRAM strips Ethernet. Only a fixed 20-byte IPv4 prefix is copied.
        if len(header) < 20 or header[0] >> 4 != 4 or header[0] & 15 < 5:
            return
        length = int.from_bytes(header[2:4], "big")
        if length < (header[0] & 15) * 4 or length > size:
            return
        with self.lock:
            for ip, name in ((header[12:16], "tx"), (header[16:20], "rx")):
                item = self.devices.get(bytes(ip))
                if item is not None:
                    item[name] += length
                    item["seen"] = int(when)

    def capture(self):
        buffer = bytearray(20)
        while not self.stop.is_set():
            try:
                size, _, _, _ = self.sock.recvmsg_into([buffer], 0, socket.MSG_TRUNC)
                if size >= 20:
                    self.record(buffer, size, time.time())
            except socket.timeout:
                continue
            except OSError as exc:
                with self.lock:
                    self.device_status = "stopped: " + str(exc)
                break

    def sample(self, mono=None, wall=None):
        mono = time.monotonic() if mono is None else mono
        wall = int(time.time() if wall is None else wall)
        try:
            values = self.reader().get(self.interface)
        except OSError:
            values = None
        with self.lock:
            if not values:
                self.error = "Interface unavailable. Check the selected interface."
                self.last = None
                return
            self.error = ""
            prior = self.last
            self.last = (mono, values)
            if prior is None or mono <= prior[0]:
                for item in self.devices.values():
                    item["before"] = (item["rx"], item["tx"])
                return
            elapsed = mono - prior[0]
            diff = [a - b for a, b in zip(values, prior[1])]
            if min(diff) < 0:
                self.resets += 1
                self.series.clear()
                for item in self.devices.values():
                    item["before"] = None
                return
            self.total = [a + b for a, b in zip(self.total, diff)]
            self.series.append([wall, round(diff[0]*8/elapsed), round(diff[1]*8/elapsed)])
            if self.device_status == "observing":
                for item in self.devices.values():
                    pair = item["rx"], item["tx"]
                    if item["before"] is not None and item["seen"] is not None:
                        item["history"].append([wall] + [round((a-b)*8/elapsed) for a,b in zip(pair,item["before"])])
                    item["before"] = pair

    def loop(self):
        while not self.stop.wait(1):
            self.sample()

    def start(self):
        self.sample()
        for action in ([self.capture] if self.sock is not None else []) + [self.loop]:
            thread = threading.Thread(target=action, daemon=True)
            self.threads.append(thread)
            thread.start()

    def close(self):
        self.stop.set()
        for thread in self.threads:
            thread.join(2)
        if self.sock is not None:
            self.sock.close()

    def snapshot(self):
        with self.lock:
            usage = {socket.inet_ntoa(key): {"rx": v["rx"], "tx": v["tx"],
                     "seen": v["seen"], "history": list(v["history"])}
                     for key, v in self.devices.items() if v["seen"] is not None}
            names = ("rx", "tx", "rx_packets", "tx_packets", "rx_errors", "tx_errors", "rx_drops", "tx_drops")
            return {"interface": self.interface, "started": self.started, "history": list(self.series),
                    "totals": dict(zip(names, self.total)), "device_status": self.device_status,
                    "devices": usage, "error": self.error, "resets": self.resets}
