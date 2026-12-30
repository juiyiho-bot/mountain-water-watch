"""用模擬山谷產生介面示範資料。走的是和正式更新相同的程式。

python pipeline/make_demo.py
"""
import datetime as dt, json, pathlib, shutil, sys
import numpy as np
HERE = pathlib.Path(__file__).parent
sys.path.insert(0, str(HERE.parent / "tests"))
import world
import scan, track


def main():
    out = HERE.parent / "web/demo-data"; shutil.rmtree(out, ignore_errors=True); out.mkdir(parents=True)
    conf = json.loads((HERE / "sites.json").read_text("utf-8")); cfg = conf["settings"]; r = np.random.default_rng(7)
    a, end = dt.date(2025, 4, 1), dt.date(2026, 4, 20); days = {}
    for i in range(0, (end - a).days, 9):
        d = a + dt.timedelta(days=i); wetter = .5 if d.month in (5, 6, 8) else .3
        c = r.random(); days[d.isoformat()] = 0 if c > wetter + .15 else round(float(r.uniform(.05, .35)), 2) if c > .22 else .95
    days["2025-07-14"], days["2025-09-19"], days["2025-09-28"] = 0, 0, 0
    w = world.World(days)
    demo = {"id": "demo", "name": "模擬示範湖區", "area": "虛構地點", "point": [121.194, 23.5], "exact": True, "radius_m": 2600, "bbox": [121.176, 23.483, 121.213, 23.517],
            "note": "電腦產生的山谷，用來示範介面：7 月崩塌成湖、9 月下旬潰決、冬季有陰影和積雪。", "source": "", "marks": [["2025-07-20", "崩塌"], ["2025-09-23", "潰決"]]}
    track.update_site(demo, {**cfg, "history_days": (end - a).days}, out, a, end, w.find, w.read, w.dem, None)
    more = {(dt.date(2024, 8, 1) + dt.timedelta(days=i)).isoformat(): 0 for i in range(0, 240, 20)}
    v = world.World({**more, **days})
    res = scan.scan_cell("demo", [121.15, 23.45, 121.25, 23.55], cfg, out, [], dt.date(2024, 8, 1), end, v.find, v.read, v.dem, occurrence=lambda g: np.zeros((g["h"], g["w"]), np.uint8))
    res["events"] = [e for e in res["events"] if e["kind"] != "channel"]
    scan.write_scan(out, [res], end, cfg); shutil.rmtree(out / "state")
    track.write_index({**conf, "sites": conf["sites"] + [demo]}, out, demo=True)


if __name__ == "__main__":
    main()
