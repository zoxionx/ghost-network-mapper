"""Show the latest completed mapper report on this computer."""
import argparse
import html
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
from utils.device_identity import clean, load_profiles, identify

CSS = """
*{box-sizing:border-box}body{background:#0c141c;color:#eff6fb;font:15px/1.5 system-ui;margin:0}
main{max-width:1360px;margin:auto;padding:36px 4%}header,section{display:flex;align-items:center;justify-content:space-between;gap:15px;flex-wrap:wrap}
h1{font-size:28px;letter-spacing:-1px;margin:0}small,.muted,footer{color:#9eb5c7;font-size:13px}
b,em{color:#88e6c5;font-style:normal}section{margin:24px 0}article{border:1px solid #293c4d;border-radius:12px;padding:15px 20px;background:#12202c;flex:1;min-width:145px}
article strong{display:block;font-size:28px}input,button,a{background:#182b38;color:#eff6fb;padding:9px 14px;border-radius:8px;border:1px solid #385264;font:inherit}
button,a{cursor:pointer;color:#88e6c5;text-decoration:none}form{display:flex;gap:8px;flex-wrap:wrap}
table{width:100%;border-collapse:collapse;white-space:nowrap}td,th{padding:14px;text-align:left;border-bottom:1px solid #293c4d;font-size:14px}
th{color:#b4c6d7;background:#182937;font-size:12px;text-transform:uppercase;letter-spacing:.6px}
td small{display:block}.scroll{overflow:auto;border-radius:10px;border:1px solid #293c4d;background:#111e29;margin:15px 0}
footer{margin-top:20px}p{overflow-wrap:anywhere}.warning{color:#ffd086}tr:last-child td{border:none}
"""


def latest(folder):
    files = []
    for p in folder.glob("scan_report_*.json"):
        try:
            if p.is_symlink() or not p.is_file():
                continue
            files.append((p.stat().st_mtime_ns, p))
        except OSError:
            continue
    skipped = 0
    for _, p in sorted(files, reverse=True)[:20]:
        try:
            with p.open("rb") as stream:
                data = stream.read(16_000_001)
            if len(data) > 16_000_000:
                raise ValueError("Report too large")
            doc = json.loads(data)
            if isinstance(doc, dict) and isinstance(doc.get("hosts"), list) and all(isinstance(h, dict) for h in doc["hosts"]):
                return doc, skipped
        except (ValueError, OSError, RecursionError):
            pass
        skipped += 1
    return None, skipped


def page(folder, query="", refresh=True):
    report, skipped = latest(folder)
    warning = ""
    if skipped:
        warning = "Skipped {} unreadable, incomplete or oversized report(s).".format(skipped)
    try:
        labels = load_profiles()
    except (ValueError, OSError):
        labels = {}
        warning += " Check your device labels file."
    report = report or {}
    hosts = report.get("hosts", [])
    info = report.get("scan_info")
    info = info if isinstance(info, dict) else {}
    rows = []
    known = hints = 0
    esc = html.escape
    for h in hosts:
        d = identify(h, labels)
        saved = h.get("identity")
        if isinstance(saved, dict) and d["model_source"] != "local label" and d["manufacturer_source"] != "local label" and d["name"] == (clean(h.get("hostname")) or "Unknown"):
            # Preserve a saved report's labels if there is no current local override.
            for key in ("model","manufacturer","name"):
                old = clean(saved.get(key))
                if old and saved.get(key+"_source") == "local label":
                    d[key], d[key+"_source"] = old, "saved label"
            if clean(saved.get("name")) and clean(saved.get("name")) != clean(h.get("hostname")):
                d["name"] = clean(saved.get("name"))
        known += d["model"] != "Unknown"
        hints += d["model_source"] == "hostname hint"
        os_data = h.get("os")
        os_name = clean(os_data.get("os_name")) if isinstance(os_data,dict) else clean(os_data)
        cells = [(d["name"],clean(h.get("hostname")) if d["name"]!=clean(h.get("hostname")) else ""),
                 (clean(h.get("ip")),clean(h.get("mac"))),
                 (d["manufacturer"],d["manufacturer_source"]),
                 (d["model"],d["model_source"]),
                 (d["adapter_vendor"],d["mac_type"]), (os_name,clean(h.get("state")))]
        if query.casefold() not in " ".join(v for cell in cells for v in cell).casefold():
            continue
        rows.append("<tr>"+"".join("<td>{}<small>{}</small></td>".format(esc(a or "Unknown"),esc(b)) for a,b in cells)+"</tr>")
    counts=[("Addresses",len(hosts)),("Model available",known),("Hostname hints",hints),("Model unknown",len(hosts)-known)]
    stats="".join("<article><small>{}</small><strong>{}</strong></article>".format(a,b) for a,b in counts)
    if not report:
        message="Waiting for a completed scan in the reports folder."
    elif not hosts:
        message="The latest report contains no devices."
    else:
        message="No matching devices."
    table="".join(rows) or '<tr><td colspan="6">'+message+'</td></tr>'
    reload_tag = '<meta http-equiv="refresh" content="12">' if refresh else ""
    scope=esc(clean(info.get("network")) or "No report")
    timestamp=esc(clean(info.get("timestamp")) or "Waiting")
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">{reload_tag}
<title>Ghost Network Mapper · Devices</title><style>{CSS}</style></head>
<body><main><header><div><b>GHOST NETWORK MAPPER</b><h1>Device inventory</h1>
<small>{scope} · Last scan {timestamp}</small></div>
<a href="{'/?pause=1' if refresh else '/'}">{'Pause refresh' if refresh else 'Resume refresh'}</a></header>
<section>{stats}</section><p class="warning">{esc(warning)}</p>
<form method="get" action="/"><input name="q" aria-label="Search devices" placeholder="Filter devices" maxlength="120" value="{esc(query)}">
<input type="hidden" name="pause" value="1"><button>Search</button><a href="/">Reset</a></form>
<div class="scroll"><table><thead><tr><th>Name</th><th>IP / MAC</th><th>Manufacturer</th>
<th>Model</th><th>Adapter vendor</th><th>OS / state</th></tr></thead><tbody>{table}</tbody></table></div>
<footer>{len(rows)} of {len(hosts)} addresses shown · {'Checks for completed reports every 12 seconds' if refresh else 'Refresh paused'}.
Hostname hints are unverified. Adapter vendor describes the network interface. This page reads saved reports only.</footer></main></body></html>"""


def serve(folder,port):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):
            pass

        def do_GET(self):
            if self.headers.get("Host") not in ("127.0.0.1:"+str(self.server.server_port),"localhost:"+str(self.server.server_port)):
                return self.send_error(403)
            url = urlsplit(self.path)
            if url.path != "/":
                return self.send_error(404)
            params = parse_qs(url.query)
            data = page(folder, params.get("q",[""])[0][:120], "pause" not in params).encode("utf8")
            self.send_response(200)
            self.send_header("Content-Type","text/html; charset=utf-8")
            self.send_header("Content-Security-Policy","default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
            self.send_header("Cache-Control","no-store")
            self.send_header("Referrer-Policy","no-referrer")
            self.send_header("Content-Length",str(len(data)))
            self.end_headers()
            self.wfile.write(data)
    return ThreadingHTTPServer(("127.0.0.1",port),Handler)


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reports",type=Path,default=Path("reports"))
    parser.add_argument("--port",type=int,default=8765)
    opts=parser.parse_args()
    if not 0 <= opts.port <= 65535:
        parser.error("Select a port from 0 to 65535")
    with serve(opts.reports,opts.port) as server:
        print(f"Open http://127.0.0.1:{server.server_port}/ on this computer. Press Ctrl+C to stop.",flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
