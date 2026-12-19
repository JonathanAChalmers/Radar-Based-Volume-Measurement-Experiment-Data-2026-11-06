# Radar-Based Volume Measurement – Experiment Data (2026-11-06)

Raw measurement data from the Acconeer A121 radar, recorded 2026-11-06 for the
project report on radar-based level/volume measurement in a tank
(MCC146, Chalmers University of Technology).

The raw `.h5` files and the full processing chain are shared so that readers can
reproduce the results in the report themselves, starting from the raw data.

## Contents

| File                    | Description                                                        |
|-------------------------|--------------------------------------------------------------------|
| `*.h5`                  | Raw radar recordings (Acconeer A121), 40 files                     |
| `1_convert_h5.py`       | Step 1: raw data → mean echo (distance, amplitude) per file        |
| `2_extract_settings.py` | Step 2: radar settings stored in each file → one table             |
| `3_make_summary.py`     | Step 3: surface detection, height errors and per-preset statistics |
| `requirements.txt`      | Python packages needed                                             |

## File naming

`file number = 10 × volume in litres + preset`

| File     | Volume | Preset |
|----------|--------|--------|
| `3.h5`   | 0 L    | 3      |
| `12.h5`  | 1 L    | 2      |
| `115.h5` | 11 L   | 5      |

Volumes: 0, 1, 4, 8 and 11 L. Presets: 1–8.

## Presets

| Preset | Profile | Receiver gain | HWAAS |
|--------|---------|---------------|-------|
| 1      | 3       | 0             | 1     |
| 2      | 3       | 8             | 1     |
| 3      | 3       | 8             | 256   |
| 4      | 3       | 0             | 256   |
| 5      | 1       | 0             | 1     |
| 6      | 1       | 8             | 1     |
| 7      | 1       | 8             | 256   |
| 8      | 1       | 0             | 256   |

## Reference water heights (ruler)

| Volume | 0 L  | 1 L   | 4 L    | 8 L    | 11 L   |
|--------|------|-------|--------|--------|--------|
| Height | 0 mm | 40 mm | 150 mm | 290 mm | 393 mm |

## How to reproduce the results

Requires Python 3.8 or later.

1. Download the repository (**Code → Download ZIP**) and unzip it.
2. Open a terminal in the unzipped folder and install the packages:

       pip install -r requirements.txt

3. Run the three steps in order:

       python 1_convert_h5.py
       python 2_extract_settings.py
       python 3_make_summary.py

No paths need to be edited. All results are written to a new folder `output/`:

| Output                         | Created by | Content                                          |
|--------------------------------|------------|--------------------------------------------------|
| `output/mean_echo/<file>.csv`  | step 1     | Distance (mm) and mean amplitude over all sweeps |
| `output/plots/<file>.png`      | step 1     | All sweeps and the mean, for a visual check      |
| `output/overview.csv`          | step 1     | Frames, peak position and saturated frames       |
| `output/settings.csv`          | step 2     | Radar settings per file                          |
| `output/summary.csv`           | step 3     | Surface distance, height error, SNR etc. per file |
| `output/summary_presets.csv`   | step 3     | Mean error, bias, line fit etc. per preset       |
| `output/summary_macros.tex`    | step 3     | Values used directly by the LaTeX figures        |

Step 3 also prints the tables used in the report to the terminal.

## Method in short

- **Step 1:** amplitude = |I + jQ|, averaged over all sweeps and frames.
  Distance per point = `(start_point + i · step_length) · 2.502274 mm`.
- **Step 3:** the surface is the peak of the mean echo (sub-sample position from a
  parabola through three points). The distance to the tank bottom, h_t, is each
  preset's own 0 L reading. Measured height = h_t − surface distance, and the
  error is measured height − ruler height.
