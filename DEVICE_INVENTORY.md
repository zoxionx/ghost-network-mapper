# Dashboard and device guide

[Install on Kali](README.md#install-on-kali) · [Device labels](#remember-a-confirmed-device) · [Per-device usage](#optional-device-accounting-on-your-network) · [Wi-Fi security](#wi-fi-security)

## Dashboard options

Run the server from a terminal on the computer where you will open the dashboard. It listens on loopback. Use your regular account for normal monitoring.

| Option | Purpose |
| --- | --- |
| `-i`, `--interface` | Select the Linux interface for counters and client Wi-Fi events. The default follows the lowest-metric IPv4 default route, then the first non-loopback interface. |
| `--reports PATH` | Read a folder containing `scan_report_*.json`. Defaults to `reports` in the current working directory. |
| `--port NUMBER` | Change the HTTP port from 8765. Use 0 to request an available port and read the URL from the terminal. |
| `--device-usage` | Enable optional IPv4 counters for inventory addresses. Requires Linux raw socket access. |
| `--wifi` | Start Wi-Fi watch with the server. The browser can start or stop the watch later. |
| `--trusted-bssid MAC` | Identify a verified access point for this network name. Repeat for additional radios. |
| `--wifi-monitor IFACE` and `--watch-bssid MAC` | Use together for one authorized radio with a separate adapter already in monitor mode. |

<details>
<summary>View the dashboard help screenshot</summary>

![Output of python3 device_dashboard.py --help](screenshots/dashboard-help.png)

</details>

### Working with private reports

The [quick start](README.md#start-the-dashboard) uses a separate folder. Keep the same `--reports` path when adding optional features. For example, start Wi-Fi watch with your private inventory using this command.

```bash
python3 device_dashboard.py -i wlan0 --wifi --reports "$HOME/.local/state/ghost-network-mapper/reports"
```

### Reading graphs

The server samples Linux interface byte, packet, drop and error counters once per second. The 1-minute and 5-minute graphs show receive and send rates. Session totals start when the dashboard launches. Restarting it clears the in-memory traffic history. A reset of system counters clears the rate chart. Pause freezes the browser view while sampling continues.

The dashboard checks the most recent 20 `scan_report_*.json` files by modification time in the reports folder roughly every 10 seconds. The history chart groups reports by the latest network value. Incomplete or oversized files above 16 MB are skipped. Click an inventory name for its details or choose Open ports for the individual service rows. Search includes IP, MAC, hostname, service and port. The JSON export contains the inventory and current usage snapshot. Keep it private.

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

Labels are stored in the current user's XDG config directory, normally `~/.config/ghost-network-mapper/devices.json`. The file is private by default. A scan launched as root may use a different config directory. The dashboard uses its own user's labels and can apply them to an older scan. MAC changes can break a match, and a shared or spoofed MAC can cause an incorrect label. IP addresses are never used to carry labels across scans.

Reports can include names, MACs and user-supplied labels. Keep reports, label files and screenshots out of public commits. Removing a label does not rewrite existing reports.

## Wi-Fi security

From the project folder, run the following on a Linux laptop connected to your own Wi-Fi. Replace wlan0 with your managed Wi-Fi interface.

    python3 device_dashboard.py -i wlan0 --wifi

Open http://127.0.0.1:8765/. Without the flag, choose **Start Wi-Fi watch** on the dashboard. Stop clears the session history and reference network. Pause freezes the display while monitoring continues. No new Python packages are needed. The client listener uses iw and the access point comparison uses NetworkManager's nmcli. The two sources work independently. Missing commands, unavailable interfaces and listener failures appear in the panel. An Ethernet-only VM cannot provide its host's Wi-Fi events.

### What counts as suspicious

- The default listener counts deauthentication, disassociation and disconnect notifications for the selected interface. Three events of one kind in 30 seconds trigger a warning. A generic disconnect never counts as deauthentication. Locally requested disconnections are ignored when the driver labels them. This only covers events the driver exposes for this laptop.
- Every eight seconds the dashboard reads NetworkManager's existing Wi-Fi cache without forcing a scan. It compares the exact first connected network name with other cached advertisements of that name. The first connected access point is an unverified session reference. Unknown access points merit review. Changes such as a protected network name appearing open receive a stronger warning. A stale cache, roaming, dual-band routers, and repeaters can produce benign warnings. A clone matching the same address and security may evade detection.
- For stronger comparison, verify your access point radio MAC addresses in the router or controller first. Pass one `--trusted-bssid` option for each legitimate radio on that SSID. Do not use the phone MAC or router WAN address. The following addresses are examples.

      python3 device_dashboard.py -i wlan0 --wifi --trusted-bssid 00:11:22:33:44:55 --trusted-bssid 00:11:22:33:44:66

- When you change networks, stop and restart the watch. Restart the server with the appropriate trusted list if necessary. The graph shows up to one minute of activity. The session log keeps 60 alerts. The same burst category has a one-minute cooldown. Repeated identical access-point alerts are suppressed for ten minutes. The export includes Wi-Fi metadata, so keep it private.

### Optional passive radio

For wider deauthentication coverage use a separate, already configured monitor-mode adapter on the correct channel with existing TShark capture permission. Supply both `--wifi-monitor` and `--watch-bssid` for one authorized access point. The watch BSSID limits frame counts. It does not add a trusted identity for the SSID comparison.

    python3 device_dashboard.py -i wlan0 --wifi --wifi-monitor mon0 --watch-bssid 00:11:22:33:44:55

Ghost Network Mapper never enables monitor mode, switches channels or transmits test frames. TShark filters for deauthentication and disassociation management frames scoped to the selected BSSID. Only the frame subtype reaches the counter. The dashboard keeps neither packet files nor client address lists from that listener. Twelve frames of a single kind in 10 seconds trigger a radio alert. Driver events and radio frames remain separate because they may reflect the same incident. The thresholds are initial heuristics. Channel coverage, packet loss, legitimate maintenance and spoofing affect interpretation.

For an unexpected open copy of a protected network, avoid entering credentials. Check your router's access point list and event logs. A warning alone cannot identify an attacker or confirm a compromise.

### Check the watch safely

1. Confirm the network name, connected BSSID and interface shown in the panel against the network you manage.
2. Verify that the access point cache reports a recent read and that the client listener says **Listening to driver events**. An unconfigured optional radio is expected on a single-adapter setup.
3. Expand **Session alerts** to review the time and reason for each warning. A quiet chart is meaningful only when its source is available.
4. For a repeatable check without disconnecting devices or transmitting frames, run the [offline Wi-Fi tests](DEVELOPMENT.md#offline-tests).
