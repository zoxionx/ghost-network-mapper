# Working on Ghost Network Mapper

[Installation and first run](README.md) · [Dashboard guide](DEVICE_INVENTORY.md)

## Project structure

| Location | Responsibility |
| --- | --- |
| [main.py](main.py) | Parse CLI options, collect the inventory, print summaries and write a timestamped JSON report. |
| [scanner](scanner/) | Wrap the system Nmap executable with `python-nmap` for discovery and optional service and OS results. |
| [visualizer/graph.py](visualizer/graph.py) | Render the optional star diagram using NetworkX and Matplotlib. |
| [utils/device_identity.py](utils/device_identity.py) | Combine report fields, hostname hints and local MAC labels. Record the source of model and manufacturer values. |
| [utils/inventory.py](utils/inventory.py) | Validate recent reports, normalize device fields and isolate history by network. |
| [utils/usage.py](utils/usage.py) | Sample Linux interface counters and handle optional inventory-scoped IPv4 accounting. |
| [utils/wifi_watch.py](utils/wifi_watch.py) | Compare cached radios, count Wi-Fi events and maintain session alerts. |
| [device_dashboard.py](device_dashboard.py) | Serve the loopback UI and local JSON endpoints. |
| [dashboard](dashboard/) | HTML, CSS and JavaScript for the charts, detail dialog, filters and JSON export. |
| [tests](tests/) | Offline regression tests for device identity, reports, local HTTP behavior, counters and Wi-Fi signals. |

## Report format

The CLI writes `reports/scan_report_YYYYMMDD_HHMMSS.json` relative to the working directory. The dashboard reads the most recent valid report by file modification time. The browser export wraps normalized `inventory` and `usage` data. It has a different schema from the CLI input.

This abbreviated example describes a discovery-only run.

```json
{
  "scan_info": {
    "network": "192.0.2.0/24",
    "timestamp": "2026-12-19T14:19:00",
    "duration_seconds": 2.4,
    "port_scan_enabled": false,
    "os_detection_enabled": false,
    "port_range": null
  },
  "hosts": [
    {
      "ip": "192.0.2.4",
      "hostname": "Galaxy-A54.local",
      "state": "up",
      "mac": "02:00:5E:00:53:04",
      "vendor": ""
    }
  ]
}
```

New reports also include `identity`. The reader can derive identity hints for older records. For a service check, `port_check` distinguishes completed and failed checks. A port row includes `port`, `protocol`, `state` and `service`. Only explicit open states contribute to the dashboard's open-port count. Missing results can mean the host was never checked.

## Offline tests

Run from the repository root on Linux. These tests use temporary files, example records and loopback HTTP. The CLI tests replace discovery with local fixtures. No Wi-Fi adapter is required.

```bash
python3 -m unittest discover -s tests -v
python3 -m unittest discover -s tests -p 'test_wifi_watch.py' -v
```

With Node.js installed, check the frontend syntax with `node --check dashboard/app.js`. The dashboard itself needs no Node.js runtime.

For a manual check, launch `python3 device_dashboard.py --reports "$(mktemp -d)"`. Open the printed URL. Verify the empty inventory, check the interface counters, then try **Pause**, **Resume** and **Refresh**. Stop with Ctrl+C.

## Documentation images

The CLI images show output from `print_host_summary` with example records and the dashboard's `--help` command. The two dashboard illustrations use the chart routines in `dashboard/app.js` with offline counters and example alerts in a condensed layout. No example packets or events feed the running product.

When updating images, use isolated reports and fictional addresses. Check for private hostnames, network names, device identifiers and local paths before committing. Review `git status --short` for accidental reports or exports. Ignore rules do not protect already tracked files.
