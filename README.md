# Radar-Based Volume Measurement – Experiment Data (2026-11-06)

Raw measurement data from the Acconeer A121 radar, recorded 2026-11-06 for the
project report on radar-based level/volume measurement in a tank
(MCC146, Chalmers University of Technology).

The raw `.h5` files are shared so that readers can verify our processing themselves
instead of relying on our already processed tables.

## Contents

| File        | Description                                            |
|-------------|--------------------------------------------------------|
| `*.h5`      | Raw radar recordings (Acconeer A121)                   |
| `main.py`   | Script that extracts the radar settings to a CSV table |
| `README.md` | This file                                              |

## File naming

Each file is named `<volume in litres><preset number>.h5`.
The last digit is the preset, the digits before it are the volume.
For 0 L the leading zero is omitted.

| File     | Volume | Preset |
|----------|--------|--------|
| `3.h5`   | 0 L    | 3      |
| `12.h5`  | 1 L    | 2      |
| `115.h5` | 11 L   | 5      |

## How to run `main.py`

Requires Python 3.6 or later. No extra packages are needed.

1. Download the repository (**Code → Download ZIP**) and unzip it.
2. Open `main.py` and replace `<sökväg till mappen med .h5-filerna>` with the path
   to the unzipped folder.
3. Run:

```
python main.py
```

Alternatively, give the path directly without editing the file:

```
python main.py "path/to/folder"
```

The script reads the settings stored in each `.h5` file and writes them to
`last/installningar.csv` (semicolon-separated, one row per file), with columns such as
profile, PRF, HWAAS, receiver gain, start point, number of points, step length,
sweeps per frame and frame rate.

**Note:** `main.py` extracts the radar *settings* only, not the measured sweep data.
