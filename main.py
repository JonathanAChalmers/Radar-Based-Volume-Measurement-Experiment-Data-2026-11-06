import re, glob, os, csv, json, sys, time

# Skriv sökvägen till mappen med .h5-filerna mellan citattecknen, t.ex.
# MAPP = r"C:\Users\namn\Downloads\Radar-Based-Volume-Measurement-Experiment-Data"
MAPP = r"<sökväg till mappen med .h5-filerna>"

if len(sys.argv) > 1:          # alternativt: python main.py "sökväg"
    MAPP = sys.argv[1]
if MAPP.startswith("<"):
    sys.exit("Ange sökvägen till mappen med .h5-filerna i MAPP högst upp i main.py.")
UT = os.path.join(MAPP, "last")
os.makedirs(UT, exist_ok=True)

KOLUMNER = ["fil", "profile", "prf", "hwaas", "receiver_gain", "start_point",
            "num_points", "step_length", "sweeps_per_frame", "frame_rate",
            "phase_enhancement", "iq_imbalance_compensation", "enable_tx",
            "amplitud_metod"]


def sort_nyckel(p):
    n = os.path.splitext(os.path.basename(p))[0]
    return (0, int(n), p) if n.isdigit() else (1, 0, p)


def las(fil):
    raw = open(fil, "rb").read()
    m = re.search(rb'\{"groups".*?"update_rate":[^}]*\}', raw, re.S)
    if not m:
        raise ValueError("hittade inga inställningar i filen")
    cfg = json.loads(m.group(0).decode("utf-8", "replace"))
    rad = {}
    for grupp in cfg["groups"]:
        for sensor, sc in grupp.items():
            rad["sweeps_per_frame"] = sc.get("sweeps_per_frame")
            rad["frame_rate"] = sc.get("frame_rate")
            subs = sc.get("subsweeps", [])
            sub = subs[0] if subs else {}
            for k in ("profile", "prf", "hwaas", "receiver_gain", "start_point",
                      "num_points", "step_length", "phase_enhancement",
                      "iq_imbalance_compensation", "enable_tx"):
                v = sub.get(k)
                if isinstance(v, str):
                    v = v.replace("PROFILE_", "").replace("PRF_", "").replace("_MHz", " MHz").replace("_", ".")
                    if k == "prf":
                        v = v.replace(".MHz", " MHz")
                rad[k] = v
            if len(subs) > 1:
                rad["profile"] = f"{rad.get('profile')} (+{len(subs)-1} subsweeps)"
            break
        break
    am = re.search(rb'amplitude_method\W{1,6}([A-Za-z_]+)', raw)
    rad["amplitud_metod"] = am.group(1).decode() if am else ""
    return rad


filer = sorted([p for p in glob.glob(os.path.join(MAPP, "**", "*.h5"), recursive=True)
                if not p.startswith(UT)], key=sort_nyckel)
print(f"Hittade {len(filer)} h5-filer i {MAPP}\n")

rader = []
for fil in filer:
    bas = os.path.splitext(os.path.relpath(fil, MAPP))[0].replace(os.sep, "_")
    try:
        r = las(fil)
        r["fil"] = bas
        rader.append(r)
        print("OK  ", bas)
    except Exception as e:
        print("FEL ", bas, "-", e)

mal = os.path.join(UT, "installningar.csv")
try:
    g = open(mal, "w", newline="", encoding="utf-8-sig")
except PermissionError:
    mal = os.path.join(UT, f"installningar_{int(time.time())}.csv")
    g = open(mal, "w", newline="", encoding="utf-8-sig")
with g:
    w = csv.writer(g, delimiter=";")   # semikolon så svenska Excel delar upp kolumnerna
    w.writerow(KOLUMNER)
    for r in rader:
        w.writerow([r.get(k, "") for k in KOLUMNER])

print(f"\nKlart. {len(rader)} av {len(filer)} filer. Tabellen: {mal}")
if len(sys.argv) <= 1:
    input("Tryck Enter för att stänga...")