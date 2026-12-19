"""Normalize old and new scan reports for the local dashboard."""
from collections import Counter
import json
from threading import Lock
from utils.device_identity import identify, clean, load_profiles, profile_path


def reports(folder):
    files = []
    for path in folder.glob("scan_report_*.json"):
        try:
            if not path.is_symlink() and path.is_file():
                stat = path.stat()
                files.append((stat.st_mtime_ns, path, stat.st_size))
        except OSError:
            continue
    return sorted(files, reverse=True)[:20]


def read_report(path):
    with path.open("rb") as f:
        data = f.read(16_000_001)
    if len(data) > 16_000_000:
        raise ValueError("Oversized report")
    doc = json.loads(data)
    if not isinstance(doc, dict) or not isinstance(doc.get("hosts"), list) or not all(
            isinstance(h, dict) for h in doc["hosts"]):
        raise ValueError("Invalid report")
    return doc


def latest(folder):
    skipped = 0
    for _, path, _ in reports(folder):
        try:
            return read_report(path), skipped
        except (OSError, ValueError, RecursionError):
            skipped += 1
    return None, skipped


def extract_ports(host, info):
    data = host.get("ports")
    if host.get("port_check") == "failed":
        return "Failed", [], {}
    if not isinstance(data, list) or info.get("port_scan_enabled") is False:
        return "Not checked", [], {}
    states, ports = Counter(), {}
    for row in data:
        if not isinstance(row, dict):
            continue
        port = str(row.get("port", ""))
        if not port.isascii() or not port.isdigit() or len(port) > 5 or not 0 < int(port) <= 65535:
            continue
        status = clean(row.get("state")).lower() or "unspecified"
        states[status] += 1
        if status == "open":
            protocol = clean(row.get("protocol")).lower() or "tcp"
            ports[(int(port), protocol)] = {"port": int(port), "protocol": protocol,
                                          "service": clean(row.get("service")) or "Unknown"}
    state = "Open" if ports else "No open ports reported" if states or host.get("port_check") == "completed" else "No results"
    return state, [ports[key] for key in sorted(ports)], dict(states)


def device(host, info, labels):
    d = identify(host, labels)
    saved = host.get("identity")
    if isinstance(saved, dict) and "local label" not in (d["model_source"],d["manufacturer_source"]):
        for field in ("model","manufacturer"):
            if clean(saved.get(field)) and saved.get(field+"_source") == "local label":
                d[field], d[field+"_source"] = clean(saved[field]), "saved label"
        if d["name"] == (clean(host.get("hostname")) or "Unknown") and clean(saved.get("name")):
            d["name"] = clean(saved["name"])
    os_data = host.get("os")
    os_data = os_data if isinstance(os_data, dict) else {"os_name": os_data}
    accuracy = str(os_data.get("os_accuracy") or "")
    status, ports, states = extract_ports(host, info)
    d.update(ip=clean(host.get("ip")), mac=clean(host.get("mac")), hostname=clean(host.get("hostname")),
             state=clean(host.get("state")), os=clean(os_data.get("os_name")), family=clean(os_data.get("os_family")),
             accuracy=int(accuracy) if accuracy.isascii() and accuracy.isdigit() and len(accuracy) <= 3 and int(accuracy)<=100 else None,
             port_status=status, ports=ports, states=states)
    return d


def scan_info(report):
    info = report.get("scan_info")
    return info if isinstance(info, dict) else {}


def summarize(doc, labels):
    info = scan_info(doc)
    devices = [device(h, info, labels) for h in doc["hosts"]]
    scanned = [d for d in devices if d["port_status"] in ("Open", "No open ports reported")]
    return {"network": clean(info.get("network")), "time": clean(info.get("timestamp")),
            "duration": clean(str(info.get("duration_seconds", ""))), "range": clean(info.get("port_range")),
            "devices": devices, "checked": len(scanned),
            "open": sum(len(d["ports"]) for d in scanned) if scanned else None}


class Inventory:
    def __init__(self, folder):
        self.folder = folder
        self.lock = Lock()
        self.key = self.value = None

    def get(self):
        files = reports(self.folder)
        try:
            label_time = profile_path().stat().st_mtime_ns
        except OSError:
            label_time = None
        key = files, label_time
        with self.lock:
            if key == self.key:
                return self.value
            warnings = []
            try:
                labels = load_profiles()
            except (ValueError, OSError):
                warnings.append("Device labels could not be read.")
                labels = {}
            summary, history, skipped = None, [], 0
            for _, path, _ in files:
                try:
                    doc = read_report(path)
                except (ValueError, OSError, RecursionError):
                    skipped += 1
                    continue
                if summary and clean(scan_info(doc).get("network")) != summary["network"]:
                    continue
                row = summarize(doc, labels)
                if summary is None:
                    summary = row
                history.append({"time": row["time"], "count": len(row["devices"]),
                                "open": row["open"], "checked":row["checked"], "range":row["range"]})
            if skipped:
                warnings.append("Skipped %d incomplete or unreadable report(s)." % skipped)
            self.value = {"scan":summary, "history":history[::-1], "warnings":warnings}
            self.key = key
            return self.value
