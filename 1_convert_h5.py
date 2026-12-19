"""
1_convert_h5.py - step 1: raw radar data (.h5) -> mean echo per file (.csv)

Run from anywhere (paths are relative to this file):
    python 1_convert_h5.py

Reads   <repo>/*.h5                         (raw Acconeer A121 recordings)
Writes  output/mean_echo/<file>.csv         (distance in mm, mean amplitude)
        output/plots/<file>.png             (all sweeps + the mean, for a visual check)
        output/overview.csv                 (frames, peak position, saturated frames per file)
"""
import csv
import re
import traceback
from pathlib import Path

import h5py
import matplotlib
import numpy as np

matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "output"
ECHO = OUT / "mean_echo"
PLOTS = OUT / "plots"

# Distance per point in metres for step_length = 1 (A121 base step length).
# Source: <FILL IN, e.g. Acconeer A121 documentation / Exploration Tool>
STEP = 0.00250227400101721


def all_datasets(f):
    found = []
    f.visititems(lambda name, obj: found.append((name, obj))
                 if isinstance(obj, h5py.Dataset) else None)
    return found


def as_complex(ds):
    """Complex array if the dataset looks like radar IQ data, otherwise None."""
    if ds.ndim < 2 or ds.size == 0:
        return None
    d = ds[()]
    if d.dtype.names and "real" in d.dtype.names and "imag" in d.dtype.names:
        return d["real"].astype(float) + 1j * d["imag"].astype(float)
    if np.iscomplexobj(d):
        return d
    if d.dtype.kind in "iu" and d.shape[-1] == 2 and d.ndim >= 3:
        return d[..., 0].astype(float) + 1j * d[..., 1].astype(float)
    return None


def convert(path):
    # start_point and step_length are stored as JSON text inside the file
    raw = path.read_bytes()
    m1 = re.search(rb'"start_point":\s*(\d+)', raw)
    m2 = re.search(rb'"step_length":\s*(\d+)', raw)
    start = int(m1.group(1)) if m1 else 0
    step_len = int(m2.group(1)) if m2 else 1

    with h5py.File(path, "r") as f:
        data = all_datasets(f)
        candidates = [z for z in (as_complex(o) for _, o in data) if z is not None]
        n_sat = next((int(np.sum(o[()])) for n, o in data
                      if n.split("/")[-1] == "data_saturated"), -1)
    if not candidates:
        raise ValueError("no complex radar data found in the file")
    z = max(candidates, key=lambda a: a.size)  # the IQ data is the largest complex dataset

    amp = np.abs(z)
    if amp.ndim == 3:              # (frames, sweeps, points) -> (frames, points)
        amp = amp.mean(axis=1)
    dist = (start + np.arange(amp.shape[1]) * step_len) * STEP * 1000  # mm
    mean = amp.mean(axis=0)

    np.savetxt(ECHO / f"{path.stem}.csv", np.column_stack([dist, mean]), delimiter=",",
               header="avstand_mm,amplitud_medel", comments="")

    plt.figure(figsize=(8, 4))
    plt.plot(dist, amp.T, lw=0.5, alpha=0.4)
    plt.plot(dist, mean, "k", lw=2)
    plt.xlabel("Distance (mm)")
    plt.ylabel("Amplitude")
    plt.title(path.stem)
    plt.grid(alpha=0.3)
    plt.tight_layout()
    plt.savefig(PLOTS / f"{path.stem}.png", dpi=120)
    plt.close()

    return [path.stem, amp.shape[0], round(float(dist[mean.argmax()]), 1),
            round(float(mean.max()), 1), n_sat]


def main():
    ECHO.mkdir(parents=True, exist_ok=True)
    PLOTS.mkdir(parents=True, exist_ok=True)
    files = sorted(ROOT.glob("*.h5"))
    print(f"Found {len(files)} .h5 files in {ROOT}\n")

    rows = []
    for path in files:
        try:
            rows.append(convert(path))
            print("OK   ", path.name)
        except Exception as exc:
            print("ERROR", path.name, "-", exc)
            traceback.print_exc()

    with open(OUT / "overview.csv", "w", newline="", encoding="utf-8") as g:
        w = csv.writer(g)
        w.writerow(["file", "frames", "peak_mm", "peak_amplitude", "saturated_frames"])
        w.writerows(rows)
    print(f"\nDone. {len(rows)} of {len(files)} files converted -> {ECHO}")


if __name__ == "__main__":
    main()
