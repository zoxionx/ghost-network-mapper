"""Offline, evidence-labelled device identities for Ghost Network Mapper."""
import argparse
import json
import os
from pathlib import Path
import re
import tempfile
import unicodedata
from functools import lru_cache

EMPTY = {"", "unknown", "n/a", "none", "null", "unavailable", "-"}
# Match whole device labels. Do not extrapolate a model from a vendor or OS.
PATTERNS = (
    ("Samsung", r"(?:Samsung )?(Galaxy (?:[SAMFZ]\d{1,3}(?: (?:Ultra|Plus|FE|5G)){0,2}|Z (?:Flip|Fold)\d{1,2}))"),
    ("Apple", r"(iPhone (?:\d{1,2}|SE|XR|XS)(?: (?:Pro Max|Pro|Plus|Mini|Max))?)"),
    ("Google", r"(?:Google )?(Pixel \d{1,2}a?(?: (?:Pro XL|Pro|Fold))?)"),
    ("Infinix", r"(Infinix (?:Note|Hot|Smart|Zero) \d{1,2}i?(?: (?:Pro|Plus|5G)){0,2})"),
    ("TECNO", r"(Tecno (?:Spark|Camon|Pova) \d{1,2}C?(?: (?:Pro|Plus|5G)){0,2})"),
    ("Xiaomi", r"(Redmi (?:Note )?\d{1,2}[AC]?(?: (?:Pro|Plus|5G)){0,2})"),
    ("Samsung", r"(SM [A-Z]\d{3}[A-Z0-9]{0,4})"),
)


def clean(value):
    if not isinstance(value, str):
        return ""
    text = "".join(c for c in value if unicodedata.category(c)[0] != "C")
    text = " ".join(text.split())[:120]
    return "" if text.casefold() in EMPTY else text


def mac_key(mac):
    if not isinstance(mac, str) or not re.fullmatch(r"(?:[0-9a-fA-F]{2}[:-]){5}[0-9a-fA-F]{2}|[0-9a-fA-F]{12}", mac):
        return ""
    value = mac.lower().replace(":", "").replace("-", "")
    if int(value[:2], 16) & 1 or int(value, 16) == 0:
        return ""
    return ":".join(value[i:i+2] for i in range(0, 12, 2))


def profile_path():
    base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "ghost-network-mapper" / "devices.json"


def load_profiles(path=None):
    path = Path(path) if path else profile_path()
    if not path.exists():
        return {}
    if path.stat().st_size > 4_000_000:
        raise ValueError("Device labels file exceeds 4 MB")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Device labels must be a JSON object indexed by MAC")
    labels = {}
    for mac, row in data.items():
        key = mac_key(mac)
        if not key or not isinstance(row, dict) or key in labels:
            raise ValueError("Invalid or duplicate device label")
        labels[key] = {k: clean(row.get(k)) for k in ("name", "manufacturer", "model")}
    return labels


@lru_cache(maxsize=1)
def scan_profiles():
    try:
        return load_profiles()
    except (OSError, ValueError) as error:
        import sys
        print("Device labels skipped: " + str(error), file=sys.stderr)
        return {}


def identify(host, labels=None):
    labels = scan_profiles() if labels is None else labels
    mac = mac_key(host.get("mac"))
    row = labels.get(mac, {}) if mac else {}
    private = bool(mac and int(mac[:2], 16) & 2)
    name = clean(host.get("hostname"))
    vendor = clean(host.get("vendor")) if mac and not private else ""
    guess, brand = "", ""
    label = re.sub(r"[_-]+", " ", name.split(".")[0]).strip()
    for maker, pattern in PATTERNS:
        match = re.fullmatch(pattern, label, re.I)
        if match:
            guess, brand = match.group(1), maker
            if guess.upper().startswith("SM "):
                guess = guess.replace(" ", "-", 1).upper()
            break
    model = clean(row.get("model")) or clean(host.get("model")) or clean(host.get("device_model"))
    manufacturer = clean(row.get("manufacturer")) or clean(host.get("manufacturer"))
    model_source = "local label" if clean(row.get("model")) else "report" if model else "unknown"
    maker_source = "local label" if clean(row.get("manufacturer")) else "report" if manufacturer else "unknown"
    if not model and guess and (not manufacturer or manufacturer.casefold() == brand.casefold()):
        model, model_source = guess, "hostname hint"
        if not manufacturer:
            manufacturer, maker_source = brand, "hostname hint"
    return {
        "name": clean(row.get("name")) or name or "Unknown",
        "manufacturer": manufacturer or "Unknown", "manufacturer_source": maker_source,
        "model": model or "Unknown", "model_source": model_source,
        "adapter_vendor": vendor or "Unknown",
        "mac_type": "local/private" if private else "universal" if mac else "unavailable",
    }


def enrich(host):
    host["identity"] = identify(host)
    return host["identity"]


def store_label(mac, name=None, manufacturer=None, model=None, remove=False):
    key = mac_key(mac)
    if not key:
        raise ValueError("Enter a valid unicast MAC address")
    path = profile_path()
    rows = load_profiles(path)
    if remove:
        if key not in rows:
            raise ValueError("No saved label for this MAC")
        del rows[key]
    else:
        edits = {k: clean(v) for k, v in {"name": name, "manufacturer": manufacturer, "model": model}.items() if v is not None}
        if not edits:
            raise ValueError("Supply --name, --manufacturer or --model")
        rows.setdefault(key, {}).update(edits)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, tmp = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(rows, f, ensure_ascii=False, indent=2)
            f.write("\n")
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    scan_profiles.cache_clear()
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Save a private device label for future mapper reports")
    parser.add_argument("mac")
    parser.add_argument("--name")
    parser.add_argument("--manufacturer")
    parser.add_argument("--model")
    parser.add_argument("--remove", action="store_true")
    opts = parser.parse_args()
    try:
        print("Labels updated in", store_label(**vars(opts)))
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
