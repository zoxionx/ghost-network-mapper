# Device identities for Ghost Network Mapper

Use the mapper as usual on your own network. The existing summary now adds a device manufacturer, model and source for each field. The JSON report keeps the old fields and adds a nested identity object. The scanner and its network requests stay unchanged.

## Dashboard

Run `python3 device_dashboard.py` in the repository and open http://127.0.0.1:8765/ on that computer. Select the interface with `-i wlan0` if necessary. The default is the Linux interface with the lowest metric default IPv4 route, falling back to the first non-loopback interface. Use `--reports PATH` for a different report folder or `--port 8766` to avoid a port conflict. The dashboard has no extra Python dependencies.

The server samples Linux interface byte, packet, drop and error counters once per second. The 1-minute and 5-minute graphs show receive and send rates. Session totals start when the dashboard launches. Restarting it clears the in-memory traffic history. A reset of system counters clears the rate chart. Pause freezes the browser view while sampling continues.

The dashboard checks the most recent 20 scan_report_*.json files in the reports folder every 10 seconds. The history chart groups reports by the latest network value. Incomplete or oversized files above 16 MB are skipped. Click an inventory name for its details or choose Open ports for the individual service rows. Search includes IP, MAC, hostname, service and port. The JSON export contains the inventory and current usage snapshot. Keep it private.

### Reading ports

Only rows explicitly marked open count toward the total. The same port on two hosts counts twice. The dashboard reports the timestamp and range of the latest scan. It does not launch scans. To populate service results use an authorized mapper report made with the existing `--ports` option. An inventory-only scan replaces the previous results and will show ports as not checked. A failed check is labeled separately. Older empty results can be ambiguous, so they show as No results. A service label does not verify the application version.

### Optional device accounting on your network

To include per-address usage on a Linux interface where you have permission to monitor traffic, run the following from your regular account.

    sudo python3 device_dashboard.py -i wlan0 --device-usage

The optional Linux packet socket requires raw socket permission. The program opens the counter socket and drops sudo privileges before reading reports and serving HTTP. Run from a trusted checkout. The invoking user must be able to read the reports. The socket uses the first 20 bytes of visible IPv4 headers to count IP bytes for the current inventory. It stores no payloads, DNS names, remote destination history or packet files. Counters start when a matching report is loaded. Removing an address or changing its recorded MAC resets its counters. An old report or reused IP can cause incorrect attribution. The device history is limited to 60 recent samples.

Select Device usage from the breakdown menu to compare totals. A regular Wi-Fi client can usually see only its own conversations and some shared traffic. A gateway's LAN interface can give a broader view. No observation means no packet matched the address. The host interface counters include other protocols and different overhead, so adding device totals will not reproduce the interface total. One packet between two listed devices contributes to both. Battery, GPS, private messages and per-app data are unavailable.

The server binds to loopback. Other users on that computer may be able to view this data. Keep the dashboard private. Stop the process with Ctrl+C.

## How to read the identity fields

- Adapter vendor comes from the existing report's MAC vendor field. Local/private MACs have no reliable vendor lookup, so the dashboard suppresses it for those addresses.
- A hostname hint comes from a recognized model-like hostname. For example, Galaxy-A54.local yields Galaxy A54 and Samsung, both marked as hints. Hostnames can be renamed or stale. A generic hostname or vendor alone leaves the model unknown.
- A local label is a value you supplied. It takes precedence. A report field is a direct value provided in the source report. A saved label is a previously recorded label in a report.
- The original vendor, IP, hostname, OS and port fields remain available. The update adds no probes or outside lookups.

## Remember a confirmed device

Use the MAC shown for your own device. Replace the example values with the details you verified.

    python3 utils/device_identity.py 02:11:22:33:44:55 --name "Counter phone" --manufacturer Infinix --model "Note 11"

To remove the saved label for future runs, use the following.

    python3 utils/device_identity.py 02:11:22:33:44:55 --remove

Labels are stored in the current user's XDG config directory, normally ~/.config/ghost-network-mapper/devices.json. The file is private by default. A scan launched as root may use a different config directory. The dashboard uses its own user's labels and can apply them to an older scan. MAC changes can break a match, and a shared or spoofed MAC can cause an incorrect label. IP addresses are never used to carry labels across scans.

Reports can include names, MACs and user-supplied labels. Keep reports, label files and screenshots out of public commits. Removing a label does not rewrite existing reports.

## Run the offline tests

    python3 -m unittest discover -s tests -v

The tests include synthetic device records, malformed reports, a local HTTP test and no LAN traffic.
