# Device identities for Ghost Network Mapper

Use the mapper as usual on your own network. The existing summary now adds a device manufacturer, model and source for each field. The JSON report keeps the old fields and adds a nested identity object. The scanner and its network requests stay unchanged.

## View inventory

Run the following in the project directory as your normal desktop user.

    python3 device_dashboard.py

Open http://127.0.0.1:8765/ on the same computer. The dashboard reads the newest completed reports/scan_report_*.json every 12 seconds. It also accepts --reports and --port. Search pauses automatic refresh. If a new report is incomplete, the dashboard checks up to 20 recent files and warns when it skips a file. The page lists the most recent saved scan and has no live packet feed. Anyone with access to this computer's local HTTP port may be able to read it. Stop it with Ctrl+C when finished.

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

    python3 -m unittest discover -s tests -p test_device_identity.py -v

The tests include synthetic device records, malformed reports, a local HTTP test and no LAN traffic.
