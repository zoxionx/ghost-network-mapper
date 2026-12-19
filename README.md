# Ghost Network Mapper

A Kali Linux command-line tool and local dashboard for keeping track of devices on a network you manage. The CLI saves a snapshot of responding devices and their services. The dashboard reads those snapshots, graphs live interface traffic and can watch for suspicious Wi-Fi events.

[Install on Kali](#install-on-kali) · [First inventory](#create-your-first-inventory) · [Wi-Fi watch](#wi-fi-watch) · [Device labels and usage](DEVICE_INVENTORY.md) · [Troubleshooting](#troubleshooting)

![Network overview with eight example devices, receive and send rates, and open services](screenshots/network-overview.png)

*Offline preview using the dashboard chart code and example counters. The live page also has controls, history and a searchable device table. All examples below use fictional device and Wi-Fi data.*

## Install on Kali

Use the tool only on networks you own or have permission to monitor. Run commands as your regular user unless a step specifically requires elevated privileges.

```bash
git clone https://github.com/zoxionx/ghost-network-mapper.git
cd ghost-network-mapper
```

**Already cloned the project?** From your checkout, run `git switch main` and `git pull --ff-only origin main`. Save any local edits before switching branches.

### Start the dashboard

The dashboard uses the Python standard library. On a Linux machine with Python 3 installed, you can view interface usage immediately.

```bash
mkdir -p -m 700 "$HOME/.local/state/ghost-network-mapper/reports"
python3 device_dashboard.py --reports "$HOME/.local/state/ghost-network-mapper/reports"
```

Open [127.0.0.1:8765](http://127.0.0.1:8765/) **on the same computer**. Leave the terminal running. Press Ctrl+C to stop the server.

The private folder keeps your inventory separate from the older reports shipped in `reports/`. If you already have your own reports in the project folder, run `python3 device_dashboard.py` there and check the network and timestamp at the top.

### Install the CLI

In a second terminal, enter the repository folder and install Nmap and the Python dependencies. The virtual environment keeps them separate from Kali's system Python.

```bash
cd ~/ghost-network-mapper
sudo apt update
sudo apt install -y nmap python3-venv
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
nmap --version
.venv/bin/python main.py --help
```

## Create your first inventory

Check your local interface and its address range with `ip -brief address` and `ip route`. Choose the directly connected network you administer. Replace `192.168.1.0/24` below if your network uses a different range.

Run this from the repository folder. The parentheses keep the change of directory local to this command. The CLI writes to `reports/` under its working directory.

```bash
project="$PWD"
(
  cd "$HOME/.local/state/ghost-network-mapper" || exit 1
  "$project/.venv/bin/python" "$project/main.py" --network 192.168.1.0/24
)
```

Back in the browser, select **Refresh** or wait about ten seconds. Check the network and time before reading the device count. Select a name in **Devices** to see the available identity evidence. Run a new inventory when you need an updated list. Sleeping devices and devices behind client isolation may be missing.

| CLI option | What it changes |
| --- | --- |
| `-n`, `--network` | Required network in CIDR notation. |
| `-p`, `--ports` | Include TCP port results for responding hosts. Only use this where service checks are authorized. |
| `--port-range` | Limit the ports checked with `--ports`. The default range is `1-1024`. |
| `--os` | Ask Nmap for an OS estimate. This can require elevated privileges and may return Unknown. |
| `-v`, `--visualize` | Save a star diagram to `reports/network_topology.png` when hosts are found. It illustrates the inventory and does not establish physical links. |

Every completed run writes `reports/scan_report_YYYYMMDD_HHMMSS.json`. The report contains `scan_info` and `hosts`. The device list and open ports reflect the latest valid report, even while the traffic graph updates live.

## Read the dashboard

| View | What to look for |
| --- | --- |
| **Network usage** | Choose 1 or 5 minutes. Hover for rates. Received and Sent are session totals for the selected Linux interface. |
| **Open ports** | Select **All ports** or search by service. If you need service results, include `--ports` in your authorized inventory run. A later discovery-only run shows **Not checked**. |
| **Device breakdown** | Group by OS family, manufacturer or adapter vendor. [Device usage](DEVICE_INVENTORY.md#optional-device-accounting-on-your-network) requires separate accounting and only covers visible IPv4 traffic. |
| **Scan history** | Compare recent reports for the same network. Check timestamps before interpreting a change. |
| **Pause** and **Export JSON** | Pause freezes the view while sampling continues. The export includes device metadata, usage and any Wi-Fi events. Keep it private. |

### Device identity

![CLI summary showing a Samsung hostname hint and a confirmed printer label with port results](screenshots/device-summary.png)

*CLI output rendered from two example records.* A hostname can suggest a model. A verified local label takes precedence. A randomized MAC can hide the adapter vendor or break a saved match. See [how to label a phone](DEVICE_INVENTORY.md#remember-a-confirmed-device).

## Wi-Fi watch

Find your managed wireless interface with `iw dev`. Replace `wlan0` with its name. If `iw` or `nmcli` is missing, the Kali packages are `iw` and `network-manager`.

Choose **Start Wi-Fi watch** in the running dashboard if it already uses your Wi-Fi interface. To select the interface and start monitoring at launch, stop the existing server first, then run this from the project folder.

```bash
python3 device_dashboard.py -i wlan0 --wifi --reports "$HOME/.local/state/ghost-network-mapper/reports"
```

![Wi-Fi example with a deauthentication burst and an open access point using a protected network name](screenshots/wifi-security.png)

*Offline preview of the chart and session alerts with example events.* The connected access point in this example uses WPA2. A second radio advertises the same name without protection. Avoid entering credentials on the unfamiliar network and check the radio addresses and events against your router.

A warning calls for review. Mesh nodes, repeaters and normal reconnects can also trigger alerts. Check **Kali Wi-Fi events** and **Access point cache** for coverage. The [Wi-Fi guide](DEVICE_INVENTORY.md#wi-fi-security) explains thresholds, trusted radios and optional passive monitoring.

## Troubleshooting

| Symptom | First check |
| --- | --- |
| Dashboard shows unfamiliar devices on first launch | Check the report date. Use the private directory above to exclude bundled reports. |
| Waiting for a completed scan | Confirm the CLI and `--reports` point to the same reports folder. Check that your regular user can read the newest JSON. |
| `ModuleNotFoundError: nmap` | Run the CLI with `.venv/bin/python`. Check `nmap --version` separately for the system binary. |
| Interface unavailable or wrong graph | Use `ip -brief address` and pass `-i` with the correct interface name. A VM with only virtual Ethernet cannot see the host's Wi-Fi events. |
| Port 8765 is busy | Add `--port 8766` and open the URL printed in the terminal. |
| Android model shows Unknown | [Save a verified label](DEVICE_INVENTORY.md#remember-a-confirmed-device). The mapper cannot obtain GPS, battery status or private app activity from these reports. |
| Wi-Fi shows Limited coverage | Check `iw dev` and `nmcli device status`. Verify that NetworkManager manages the connected adapter. Each source reports its own status. |

## Development

See the [project structure and offline checks](DEVELOPMENT.md) and the [dashboard option reference](DEVICE_INVENTORY.md#dashboard-options). Keep personal reports, exports, device labels and real network screenshots out of commits.

Created by **Ibrahim** · [zoxionx/ghost-network-mapper](https://github.com/zoxionx/ghost-network-mapper)
