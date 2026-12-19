"""Local read-only network inventory and Linux traffic dashboard."""
import argparse
import html
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
from utils.inventory import Inventory, latest
from utils.wifi_watch import Watch, bssid
from utils.usage import Usage, counters, default_interface, drop_sudo, open_counter

STATIC = Path(__file__).resolve().parent / "dashboard"


def page(folder, query="", refresh=True, inventory=None):
    """Include an escaped summary for text browsers and startup."""
    scan = (inventory or Inventory(folder)).get()["scan"]
    rows = []
    if scan:
        for device in scan["devices"]:
            summary = " · ".join(device[k] for k in ("ip","name","manufacturer","model","adapter_vendor","os") if device[k])
            if query.casefold() in summary.casefold():
                rows.append("<p>" + html.escape(summary) + "</p>")
    if not scan:
        rows.append("<p>Waiting for a completed scan in the reports folder.</p>")
    elif not scan["devices"]:
        rows.append("<p>The latest report contains no devices.</p>")
    elif not rows:
        rows.append("<p>No matching devices.</p>")
    if query:
        rows.insert(0, "<p>Search results for " + html.escape(query) + "</p>")
    return (STATIC / "index.html").read_text(encoding="utf-8").replace("<!--initial-->", "".join(rows))


def serve(folder, port, usage=None, wifi=None):
    inventory = Inventory(folder)
    usage = usage or Usage(None)
    wifi = wifi or Watch(usage.interface)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def local_request(self):
            port = str(self.server.server_port)
            if self.headers.get("Host") not in ("127.0.0.1:"+port, "localhost:"+port):
                return False
            origin = self.headers.get("Origin")
            return not origin or origin == "http://" + self.headers["Host"]

        def do_POST(self):
            if (not self.local_request() or self.headers.get("X-Ghost-View") != "1"
                    or self.headers.get("Origin") != "http://" + self.headers.get("Host","")
                    or self.headers.get("Content-Length","0") != "0" or self.headers.get("Transfer-Encoding")):
                return self.send_error(403)
            if self.path == "/api/wifi/start":
                try:
                    wifi.start()
                except ValueError as exc:
                    return self.send_error(400, str(exc))
            elif self.path == "/api/wifi/stop":
                wifi.close()
            else:
                return self.send_error(404)
            self.send_response(204)
            self.send_header("Cache-Control","no-store")
            self.end_headers()

        def do_GET(self):
            if not self.local_request():
                return self.send_error(403)
            url = urlsplit(self.path)
            if url.path == "/":
                query = parse_qs(url.query).get("q", [""])[0][:120]
                data = page(folder, query, inventory=inventory).encode("utf-8")
                mime = "text/html"
            elif url.path in ("/app.js", "/style.css"):
                data = (STATIC / url.path[1:]).read_bytes()
                mime = "text/javascript" if url.path == "/app.js" else "text/css"
            elif url.path in ("/api/inventory", "/api/usage"):
                if self.headers.get("X-Ghost-View") != "1":
                    return self.send_error(403)
                if url.path == "/api/inventory":
                    result = inventory.get()
                    scan = result["scan"]
                    if scan:
                        usage.set_hosts(scan["devices"], scan["network"])
                    else:
                        usage.set_hosts([], "")
                else:
                    result = usage.snapshot()
                    result["wifi"] = wifi.snapshot()
                data = json.dumps(result, ensure_ascii=True, allow_nan=False).encode()
                mime = "application/json"
            else:
                return self.send_error(404)
            self.send_response(200)
            self.send_header("Content-Type", mime + "; charset=utf-8")
            self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            try:
                self.wfile.write(data)
            except (ConnectionError, BrokenPipeError):
                pass

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.inventory = inventory
    return server


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reports", type=Path, default=Path("reports"))
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("-i","--interface", help="Linux interface, defaults to the default route")
    parser.add_argument("--device-usage", action="store_true",
                        help="Count visible IPv4 traffic for addresses in your authorized inventory (Linux raw socket)")
    parser.add_argument("--wifi", action="store_true", help="Start Wi-Fi security monitoring at launch")
    parser.add_argument("--trusted-bssid", type=bssid, action="append", default=[],
                        help="Known router/AP radio MAC for this SSID. Repeat for mesh networks.")
    parser.add_argument("--wifi-monitor", help="Optional existing monitor-mode radio for scoped, passive counting")
    parser.add_argument("--watch-bssid", type=bssid, help="One authorized BSSID for the optional radio")
    args = parser.parse_args()
    if bool(args.wifi_monitor) != bool(args.watch_bssid):
        parser.error("--wifi-monitor and --watch-bssid must be supplied together")
    if not 0 <= args.port <= 65535:
        parser.error("Select a port from 0 to 65535")
    try:
        names = counters()
    except OSError:
        names = {}
    interface = args.interface or default_interface(names)
    if args.interface and args.interface not in names:
        parser.error("Interface unavailable. Found: " + ", ".join(names))
    if args.device_usage and not interface:
        parser.error("Choose a network interface with -i")
    if args.wifi_monitor and (args.wifi_monitor == interface or args.wifi_monitor not in names):
        parser.error("Choose a separate existing monitor interface for --wifi-monitor")
    if args.wifi and not interface:
        parser.error("Use -i to select the Wi-Fi interface")
    sock = None
    try:
        if args.device_usage:
            sock = open_counter(interface)
        drop_sudo()
    except (OSError, ValueError) as exc:
        if sock is not None:
            sock.close()
        parser.error(str(exc) + ". For interface-only usage, run without --device-usage as a regular user.")
    usage = Usage(interface, sock=sock)
    wifi = Watch(interface, args.trusted_bssid, args.wifi_monitor, args.watch_bssid)
    try:
        with serve(args.reports, args.port, usage, wifi) as server:
            scan = server.inventory.get()["scan"]
            if scan:
                usage.set_hosts(scan["devices"], scan["network"])
            usage.start()
            if args.wifi:
                wifi.start()
            print(f"Open http://127.0.0.1:{server.server_port}/ on this computer. Press Ctrl+C to stop.", flush=True)
            print("Interface:", interface or "unavailable", "| Device accounting:", usage.device_status, flush=True)
            server.serve_forever()
    except KeyboardInterrupt:
        pass
    except OSError as exc:
        parser.error(str(exc))
    finally:
        wifi.close()
        usage.close()


if __name__ == "__main__":
    main()
