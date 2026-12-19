"""
3_make_summary.py - step 3: builds the summary files used by the report figures.
Run 1_convert_h5.py and 2_extract_settings.py first.

Run from anywhere (paths are relative to this file):
    python 3_make_summary.py

Reads   output/mean_echo/<file>.csv     (40 files, mean echo, from step 1)
        output/settings.csv             (radar settings per file, from step 2)
        <repo>/<file>.h5                (saturation flag and single sweeps)
Writes  output/summary.csv              (one row per file)
        output/summary_presets.csv      (one row per preset)
        output/summary_macros.tex       (h_t values for LaTeX)

File numbering: file = 10 * volume_in_litres + preset  (e.g. 86 = 8 L, preset 6)
"""
from pathlib import Path

import numpy as np
import pandas as pd

try:
    import h5py  # optional: saturation flag and single sweeps from the .h5 files
except ImportError:
    h5py = None

# ---------------------------------------------------------------- settings
ROOT = Path(__file__).resolve().parent
DATA = ROOT / "output"
RAW = DATA / "mean_echo"
H5_DIR = ROOT

# Ruler reference: water height in mm for each volume in litres
REF_MM = {0: 0.0, 1: 40.0, 4: 150.0, 8: 290.0, 11: 393.0}
VOL_IDX = {vol: k for k, vol in enumerate(REF_MM)}

# Expected (profile, receiver_gain, hwaas) per preset, used as a sanity check
PRESETS = {1: (3, 0, 1), 2: (3, 8, 1), 3: (3, 8, 256), 4: (3, 0, 256),
           5: (1, 0, 1), 6: (1, 8, 1), 7: (1, 8, 256), 8: (1, 0, 256)}

# Distance radar -> tank bottom (h_t):
#   "per_preset" = each preset's own 0 L reading (cancels constant offsets per setting)
#   "global"     = mean of all 0 L readings
#   a number     = fixed value in mm, e.g. 502.7
H_T = "per_preset"

# Which point of the echo counts as the surface: "peak" or "leading_edge"
METHOD = "peak"
METHODS = {"peak": "d_peak_mm", "leading_edge": "d_lead_mm"}

FLAT_TOL = 0.01       # points within 1 % of the maximum count as a flat top
FLAT_RATIO = 0.25     # flat top wider than 25 % of the FWHM -> likely saturation
SEARCH_PTS = 10       # +- points around the mean peak when tracking single sweeps
BOUNCE_WIN_MM = 20.0  # search window around 2*d for the double bounce
PEAK_RISE = 1.41      # a separate echo must rise >= 3 dB above the lowest point before it
MAX_START_DB = 20.0   # ... and be at most 20 dB weaker than the window start

warnings = []


# ---------------------------------------------------------------- echo analysis
def find_peak(a):
    """Index of the surface echo, or None if no echo is found inside the window.

    Normally this is the highest point. If the highest point is the first point of
    the window (strong direct leakage, lens and mount reflections - mostly profile 3),
    the strongest later echo is used instead: a local maximum that rises PEAK_RISE
    times above the lowest point before it, so the falling tail from the window
    start does not count, and it may be at most MAX_START_DB weaker than the window
    start (weaker bumps are noise, not an echo).
    """
    i = int(np.argmax(a))
    if i > 0:
        return i
    best = None
    floor = a[0] / 10 ** (MAX_START_DB / 20)
    for k in range(1, len(a) - 1):
        if (a[k] >= a[k - 1] and a[k] > a[k + 1] and a[k] >= floor
                and a[k] >= PEAK_RISE * a[:k].min()):
            if best is None or a[k] > a[best]:
                best = k
    return best


def plateau(a, i):
    """First and last index of the flat top around index i."""
    lim = (1 - FLAT_TOL) * a[i]
    lo, hi = i, i
    while lo > 0 and a[lo - 1] >= lim:
        lo -= 1
    while hi < len(a) - 1 and a[hi + 1] >= lim:
        hi += 1
    return lo, hi


def peak_position(d, a, i):
    """Sub-sample peak: centre of a flat top, otherwise a parabola through 3 points."""
    lo, hi = plateau(a, i)
    if hi - lo >= 2:  # 3 or more points on the top
        return (d[lo] + d[hi]) / 2
    if 0 < i < len(a) - 1:
        y0, y1, y2 = a[i - 1], a[i], a[i + 1]
        den = y0 - 2 * y1 + y2
        shift = 0.5 * (y0 - y2) / den if den != 0 else 0.0
        return d[i] + shift * (d[i + 1] - d[i])
    return d[i]


def crossing(d, a, j, level):
    """Distance where the straight line between points j and j+1 crosses level."""
    return d[j] + (level - a[j]) * (d[j + 1] - d[j]) / (a[j + 1] - a[j])


def half_max_edges(d, a, i):
    """Interpolated half-maximum crossings before and after the peak (nan if outside)."""
    half = a[i] / 2
    before = np.flatnonzero(a[:i] < half)
    after = np.flatnonzero(a[i:] < half)
    lead = crossing(d, a, before[-1], half) if before.size else np.nan
    trail = crossing(d, a, i + after[0] - 1, half) if after.size else np.nan
    return lead, trail


def double_bounce(d, a, d_peak):
    """Strongest point within BOUNCE_WIN_MM of 2*d (surface -> mount -> surface)."""
    win = np.abs(d - 2 * d_peak) <= BOUNCE_WIN_MM
    if 2 * d_peak + BOUNCE_WIN_MM > d[-1] or not win.any():
        return np.nan, np.nan, np.nan
    k = np.flatnonzero(win)[np.argmax(a[win])]
    return d[k], 20 * np.log10(a[k] / a.max()), a[k]


# ---------------------------------------------------------------- optional .h5
def find_datasets(path, names):
    """First dataset with each wanted name, wherever it sits in the file."""
    found = {}
    with h5py.File(path, "r") as f:
        def visit(name, obj):
            leaf = name.rsplit("/", 1)[-1]
            if isinstance(obj, h5py.Dataset) and leaf in names and leaf not in found:
                found[leaf] = obj[()]
        f.visititems(visit)
    return found


def h5_stats(fil, d, i_mean):
    """Saturation share, per-sweep peak jitter and per-sweep SNR from the recording."""
    path = H5_DIR / f"{fil}.h5"
    if h5py is None or not path.exists():
        return {}
    try:
        ds = find_datasets(path, {"frame", "data_saturated"})
    except Exception as exc:  # unreadable file -> skip it, keep going
        warnings.append(f"{path.name}: could not read ({exc})")
        return {}
    out = {}
    if "data_saturated" in ds:
        out["sat_frac"] = float(np.mean(ds["data_saturated"]))
    frame = ds.get("frame")
    if frame is not None and frame.dtype.names and {"real", "imag"} <= set(frame.dtype.names):
        frame = frame["real"].astype(float) + 1j * frame["imag"].astype(float)
    if frame is None or not np.iscomplexobj(frame) or frame.shape[-1] != len(d):
        warnings.append(f"{path.name}: no usable 'frame' dataset")
        return out
    amp = np.abs(frame).reshape(-1, len(d))  # one row per sweep
    lo, hi = max(i_mean - SEARCH_PTS, 0), min(i_mean + SEARCH_PTS + 1, len(d))
    pos = [peak_position(d, row, lo + int(np.argmax(row[lo:hi]))) for row in amp]
    noise = np.median(amp.std(axis=0, ddof=1)) if len(amp) > 1 else np.nan
    out["n_sweeps"] = len(amp)
    out["sigma_mm"] = float(np.std(pos, ddof=1)) if len(pos) > 1 else np.nan
    out["snr_sweep_db"] = (float(20 * np.log10(amp[:, i_mean].mean() / noise))
                           if noise > 0 else np.nan)
    return out


def analyse(fil):
    df = pd.read_csv(RAW / f"{fil}.csv")
    d = df["avstand_mm"].to_numpy(float)
    a = df["amplitud_medel"].to_numpy(float)
    found = find_peak(a)
    i = found if found is not None else int(np.argmax(a))
    lo, hi = plateau(a, i)
    d_peak = peak_position(d, a, i)
    lead, trail = half_max_edges(d, a, i)
    d_2x, rel_2x, amp_2x = double_bounce(d, a, d_peak)
    return {
        "d_peak_mm": d_peak,
        "d_lead_mm": lead,
        "amp_peak": a[i],
        "fwhm_mm": trail - lead,             # nan if a flank is outside the window
        "n_flat": hi - lo + 1,               # points on the top (within FLAT_TOL)
        "plateau_mm": d[hi] - d[lo],         # width of that top in mm
        "edge_cut": int(found is None),      # no echo found inside the window
        "start_db": 20 * np.log10(a[0] / a[i]),  # window start vs echo (> 0: start is stronger)
        "noise_floor": float(np.median(a)),  # median of the sweep (noise + clutter)
        "d_2x_mm": d_2x,
        "rel_2x_db": rel_2x,
        "amp_2x": amp_2x,
        **h5_stats(fil, d, i),
    }


# ---------------------------------------------------------------- tables
def load_settings():
    path = DATA / "settings.csv"
    if not path.exists():
        raise SystemExit(f"{path} not found - run 2_extract_settings.py first")
    s = pd.read_csv(path)
    s["file"] = pd.to_numeric(s["file"].astype(str).str.extract(r"(\d+)", expand=False))
    s = s.dropna(subset=["file"]).astype({"file": int}).set_index("file")
    return s[~s.index.duplicated()]


def build_table(settings):
    rows = []
    files = sorted(int(p.stem) for p in RAW.glob("*.csv") if p.stem.isdigit())
    for fil in files:
        preset, volume = fil % 10, fil // 10
        if volume not in REF_MM or preset not in PRESETS:
            warnings.append(f"{fil}.csv does not follow the naming rule, skipped")
            continue
        if fil not in settings.index:
            warnings.append(f"{fil}.csv is missing in the settings file, skipped")
            continue
        s = settings.loc[fil]
        cfg = tuple(int(float(s[c])) for c in ("profile", "receiver_gain", "hwaas"))
        if cfg != PRESETS[preset]:
            warnings.append(f"file {fil}: settings say (profile, gain, hwaas) = {cfg}, "
                            f"preset {preset} should be {PRESETS[preset]}")
        rows.append({"fil": fil, "preset": preset, "volume_l": volume,
                     "vol_idx": VOL_IDX[volume], "ref_mm": REF_MM[volume],
                     "profile": cfg[0], "gain": cfg[1], "hwaas": cfg[2],
                     **analyse(fil)})
    return pd.DataFrame(rows).sort_values(["vol_idx", "preset"]).reset_index(drop=True)


def bottom_distance(df, col):
    """h_t for every row, from the 0 L readings in column col."""
    zero = df[df["volume_l"] == 0].set_index("preset")[col]
    if H_T == "per_preset":
        return df["preset"].map(zero)
    if H_T == "global":
        return pd.Series(zero.mean(), index=df.index)
    return pd.Series(float(H_T), index=df.index)


def add_errors(df):
    calib = (df["volume_l"] == 0) & (H_T == "per_preset")  # 0 L defines h_t itself
    for method, col in METHODS.items():
        cut = (df["edge_cut"] == 1) if method == "peak" else df[col].isna()
        ht = bottom_distance(df, col)
        err = (ht - df[col]) - df["ref_mm"]
        df[f"err_{method}_mm"] = err
        df[f"ok_{method}"] = (~calib & ~cut & err.notna()).astype(int)
        if method == METHOD:
            df["h_t_mm"] = ht
            df["h_meas_mm"] = ht - df[col]
    df["valid"] = df[f"ok_{METHOD}"]
    found = (df["valid"] == 1) | ((df["volume_l"] == 0) & (df["edge_cut"] == 0))
    df["err_mm"] = df[f"err_{METHOD}_mm"].where(found)  # nan = no echo found
    df["abs_err_mm"] = df["err_mm"].abs()
    df["snr_db"] = 20 * np.log10(df["amp_peak"] / df["noise_floor"])
    # A normal pulse top is ~0.1 x FWHM wide; a clipped (saturated) top is much wider.
    # The preset mean FWHM is used so cut-off echoes (no FWHM) still get a value.
    df["flat_ratio"] = df["plateau_mm"] / df.groupby("preset")["fwhm_mm"].transform("mean")
    return df


def line_fit(df):
    """Fit d = h_t - k*h per preset over all usable fill levels (0 L included).

    k should be 1. h_t from the fit does not depend on the 0 L reading alone, and
    rms_fit_mm is the scatter left when only one offset per preset is calibrated.
    """
    col = METHODS[METHOD]
    rows = []
    for p, g in df.groupby("preset"):
        g = g[(g["edge_cut"] == 0) & g[col].notna()]
        if len(g) < 3:
            rows.append({"preset": p, "n_fit": len(g)})
            continue
        k, b = np.polyfit(g["ref_mm"], g[col], 1)
        res = g[col] - (k * g["ref_mm"] + b)
        rows.append({"preset": p, "slope": -k, "ht_fit_mm": b,
                     "rms_fit_mm": float(np.sqrt((res ** 2).sum() / (len(g) - 2))),
                     "n_fit": len(g)})
    return pd.DataFrame(rows)


def preset_table(df):
    g = df.groupby("preset")
    ok = df[df["valid"] == 1].groupby("preset")
    out = g.agg(profile=("profile", "first"), gain=("gain", "first"),
                hwaas=("hwaas", "first"), fwhm_mm=("fwhm_mm", "mean"),
                snr_db=("snr_db", "mean"), flat_ratio_max=("flat_ratio", "max"))
    out["mae_mm"] = ok["abs_err_mm"].mean()
    out["bias_mm"] = ok["err_mm"].mean()
    out["n_valid"] = ok.size().reindex(out.index, fill_value=0)
    for c in ("sigma_mm", "sat_frac", "snr_sweep_db"):
        if c in df:
            out[c] = g[c].mean()
    out = out.reset_index().merge(line_fit(df), on="preset", how="left")
    out["ht_zero_mm"] = df[df["volume_l"] == 0].set_index("preset")[METHODS[METHOD]] \
        .reindex(out["preset"]).to_numpy()
    out["combo"] = (out["preset"] - 1) % 4  # x position in the bar chart
    return out


def write_macros(df):
    """h_t per preset as pgfkeys, so the LaTeX figures use the same numbers."""
    ht = df.groupby("preset")["h_t_mm"].first()
    lines = ["% Written by 3_make_summary.py - do not edit by hand"]
    lines += [f"\\pgfkeyssetvalue{{/radar/ht/{p}}}{{{v:.1f}}}" for p, v in ht.items()]
    lines.append(f"\\pgfkeyssetvalue{{/radar/ht/mean}}{{{ht.mean():.1f}}}")
    lines.append(f"\\pgfkeyssetvalue{{/radar/method}}{{{METHOD.replace('_', ' ')}}}")
    # Per file, for \echofig in LaTeX: /radar/<file>/<key>
    for r in df.itertuples():
        found = int(r.edge_cut == 0)
        bounce = int(found and np.isfinite(r.d_2x_mm))
        keys = {"vol": r.volume_l, "preset": r.preset, "found": found,
                "peak": f"{r.d_peak_mm:.1f}", "amp": f"{r.amp_peak:.1f}", "bounce": bounce,
                "bx": f"{r.d_2x_mm:.1f}" if bounce else 0,
                "by": f"{r.amp_2x:.1f}" if bounce else 0}
        lines += [f"\\pgfkeyssetvalue{{/radar/{r.fil}/{k}}}{{{v}}}" for k, v in keys.items()]
    (DATA / "summary_macros.tex").write_text("\n".join(lines) + "\n", encoding="utf-8")


# ---------------------------------------------------------------- printout
def show(table):
    print(table.to_string(index=False) if len(table) else "(none)", "\n")


def method_comparison(df):
    cols = {}
    for method in METHODS:
        e = df.loc[df[f"ok_{method}"] == 1, ["preset", f"err_{method}_mm"]]
        grp = e.groupby("preset")[f"err_{method}_mm"]
        cols[f"{method}_mae"] = grp.apply(lambda x: x.abs().mean())
        cols[f"{method}_n"] = grp.size()
    return pd.DataFrame(cols).round(2).reset_index()


def report(df, presets):
    print(f"\nMethod: {METHOD}    h_t mode: {H_T}\n")

    print("Empty tank (0 L): distance to the bottom per preset [mm]")
    show(df.loc[df["volume_l"] == 0, ["preset", "profile", "gain", "hwaas",
                                      "d_peak_mm", "d_lead_mm"]].round(1))

    print("Mean absolute error per preset [mm] for both methods "
          "(0 L calibration rows and cut-off echoes excluded)")
    show(method_comparison(df))

    print(f"Height error per file [mm] ({METHOD}); rows = preset, columns = litres, "
          "nan = no echo found")
    show(df.pivot(index="preset", columns="volume_l", values="err_mm")
           .round(1).reset_index())

    print(f"Echoes found behind a stronger window start (accepted if <= {MAX_START_DB:g} dB "
          "weaker than the start)")
    show(df.loc[df["start_db"] > 0, ["fil", "volume_l", "preset", "d_peak_mm",
                                     "start_db", "edge_cut"]].round(1))

    print(f"Per preset ({METHOD})")
    cols = ["preset", "profile", "gain", "hwaas", "mae_mm", "bias_mm", "n_valid",
            "fwhm_mm", "snr_db", "flat_ratio_max", "sigma_mm", "sat_frac", "snr_sweep_db"]
    show(presets[[c for c in cols if c in presets]].round(2))

    print("Straight-line fit d = h_t - k*h per preset (k should be 1)")
    cols = ["preset", "slope", "ht_zero_mm", "ht_fit_mm", "rms_fit_mm", "n_fit"]
    show(presets[[c for c in cols if c in presets]].round(2))

    print(f"Rows to look at (cut off, flat top > {FLAT_RATIO} x FWHM, error > 15 mm or saturated)")
    flag = (((df["valid"] == 0) & (df["volume_l"] != 0)) | (df["flat_ratio"] > FLAT_RATIO)
            | (df["abs_err_mm"] > 15) | (df.get("sat_frac", 0) > 0))
    cols = ["fil", "volume_l", "preset", "d_peak_mm", "d_lead_mm", "err_mm",
            "flat_ratio", "edge_cut", "start_db", "sat_frac"]
    show(df.loc[flag, [c for c in cols if c in df]].round(1))

    print("Double bounce: strongest point near 2*d [mm, dB relative to the main echo]")
    b = df.loc[df["d_2x_mm"].notna(), ["fil", "d_peak_mm", "d_2x_mm", "rel_2x_db"]].copy()
    b.insert(2, "two_d_mm", 2 * b["d_peak_mm"])
    show(b.round(1))

    for w in dict.fromkeys(warnings):
        print("WARNING:", w)
    if h5py is None:
        print("NOTE: h5py is not installed -> no saturation flag or single-sweep stats.")


def main():
    df = add_errors(build_table(load_settings()))
    presets = preset_table(df)
    df.to_csv(DATA / "summary.csv", index=False, float_format="%.3f", na_rep="nan")
    presets.to_csv(DATA / "summary_presets.csv", index=False,
                   float_format="%.3f", na_rep="nan")
    write_macros(df)
    report(df, presets)
    print(f"\nWrote summary.csv, summary_presets.csv and summary_macros.tex to {DATA}")


if __name__ == "__main__":
    main()