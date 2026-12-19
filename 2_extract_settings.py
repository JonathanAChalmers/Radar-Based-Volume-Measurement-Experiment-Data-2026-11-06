"""
2_extract_settings.py - step 2: radar settings of every .h5 file -> one table

Run from anywhere (paths are relative to this file):
    python 2_extract_settings.py

Reads   <repo>/*.h5             (the settings are stored as JSON text inside each file)
Writes  output/settings.csv     (one row per file)
"""
import csv
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "output"

COLUMNS = ["file", "profile", "prf", "hwaas", "receiver_gain", "start_point",
           "num_points", "step_length", "sweeps_per_frame", "frame_rate",
           "phase_enhancement", "iq_imbalance_compensation", "enable_tx",
           "amplitude_method"]
SUBSWEEP_KEYS = ("profile", "prf", "hwaas", "receiver_gain", "start_point",
                 "num_points", "step_length", "phase_enhancement",
                 "iq_imbalance_compensation", "enable_tx")


def read_settings(path):
    raw = path.read_bytes()
    m = re.search(rb'\{"groups".*?"update_rate":[^}]*\}', raw, re.S)
    if not m:
        raise ValueError("no settings found in the file")
    cfg = json.loads(m.group(0).decode("utf-8", "replace"))

    sensor_cfg = next(iter(cfg["groups"][0].values()))  # first group, first sensor
    subs = sensor_cfg.get("subsweeps", [])
    sub = subs[0] if subs else {}
    row = {"sweeps_per_frame": sensor_cfg.get("sweeps_per_frame"),
           "frame_rate": sensor_cfg.get("frame_rate")}
    for k in SUBSWEEP_KEYS:
        v = sub.get(k)
        if isinstance(v, str):  # e.g. "PROFILE_3" -> "3", "PRF_15_6_MHz" -> "15.6 MHz"
            v = (v.replace("PROFILE_", "").replace("PRF_", "")
                  .replace("_MHz", " MHz").replace("_", "."))
        row[k] = v
    if len(subs) > 1:
        row["profile"] = f"{row['profile']} (+{len(subs) - 1} subsweeps)"

    am = re.search(rb'amplitude_method\W{1,6}([A-Za-z_]+)', raw)
    row["amplitude_method"] = am.group(1).decode() if am else ""
    return row


def sort_key(path):
    return (0, int(path.stem), "") if path.stem.isdigit() else (1, 0, path.stem)


def main():
    OUT.mkdir(exist_ok=True)
    files = sorted(ROOT.glob("*.h5"), key=sort_key)
    print(f"Found {len(files)} .h5 files in {ROOT}\n")

    rows = []
    for path in files:
        try:
            rows.append({**read_settings(path), "file": path.stem})
            print("OK   ", path.name)
        except Exception as exc:
            print("ERROR", path.name, "-", exc)

    with open(OUT / "settings.csv", "w", newline="", encoding="utf-8") as g:
        w = csv.DictWriter(g, fieldnames=COLUMNS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    print(f"\nDone. {len(rows)} of {len(files)} files -> {OUT / 'settings.csv'}")


if __name__ == "__main__":
    main()
