"""已知湖區逐週追蹤：每個 ISO 週挑一張湖區看得最清楚的影像，計算湖面積。

python pipeline/track.py --out data [--site mataian] [--days 60]
"""
import argparse, datetime as dt, json, pathlib, warnings
from concurrent.futures import ThreadPoolExecutor
import numpy as np
from PIL import Image
from scipy import ndimage as nd
import core, radar, source

HERE = pathlib.Path(__file__).parent
METHOD = 3                      # 影像處理方法的版本；改雲、陰影或編碼規則時加 1，會重抓全部影像
BANDS = ("blue", "green", "red", "nir", "swir16")
PUBLIC = ("id", "name", "area", "point", "exact", "note", "source", "marks", "period", "bbox")


def week_of(d):
    y, w, _ = dt.date.fromisoformat(d).isocalendar()
    return f"{y}-W{w:02d}"


def weeks(start, end):
    d = start - dt.timedelta(days=start.weekday())
    while d <= end:
        yield week_of(d.isoformat()), d.isoformat()
        d += dt.timedelta(days=7)


def rgb_image(r, g, b):
    a = np.clip(np.dstack([r, g, b]) / 0.25, 0, 1) ** (1 / 1.4)
    return Image.fromarray((a * 255).astype(np.uint8))


class Ground:
    """一個範圍的地形：谷底遮罩與各太陽角度的陰影（角度取到 2 度，重複使用）。"""
    def __init__(self, g, dem_reader, max_rel, reach_m=4000, level=None, relief=150):
        self.n = int(reach_m / g["px_m"]); self.g = g
        self.dem = dem_reader(core.pad(g, self.n))
        self.cut = (slice(self.n, self.n + g["h"]), slice(self.n, self.n + g["w"]))
        self.valley = core.valley(self.dem, g["px_m"], max_rel, relief)[self.cut]
        self.surface = self.dem if level is None else np.maximum(self.dem, level)
        self.cache = {}

    def shade(self, sun):
        if sun is None:
            return np.zeros((self.g["h"], self.g["w"]), bool)
        k = tuple(round(v / 2) * 2 for v in sun)
        if k not in self.cache:
            self.cache[k] = core.cast_shade(self.surface, self.g["px_m"], *k)[self.cut]
        return self.cache[k]


def focus_mask(g, point, radius_m):
    cx, cy = core.ll_px(g, *point)
    y, x = np.ogrid[:g["h"], :g["w"]]
    return np.hypot(x - cx, y - cy) * g["px_m"] <= radius_m


def off_target(folder, dates):
    """和歷次影像的中位數比對，找出定位偏移超過 1 個像元的影像。"""
    if len(dates) < 5:
        return {}
    pick = dates[::max(1, len(dates) // 40)]
    load = lambda d: (lambda m, _n, _r, ok: np.where(ok, m, np.nan).astype("float32"))(*core.decode(np.array(Image.open(folder / f"{d}_idx.png"))))
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        ref = np.nanmedian(np.stack([load(d) for d in pick]), 0)
    ref = np.where(np.isnan(ref), np.nanmean(ref), ref); bad = {}
    for d in dates:
        dx, dy, sharp = core.shift(load(d), ref)
        if sharp >= 20 and max(abs(dx), abs(dy)) > 1:
            bad[d] = f"定位偏移約 {round(float(np.hypot(dx, dy)) * 10)} 公尺"
    return bad


def measure(folder, dates, zone, th, bad, since=""):
    """各期湖面積，以及被雲或陰影遮住、但前後期是湖面的面積。"""
    a = 100.0; got = []
    for d in dates:
        m, n, r, ok = core.decode(np.array(Image.open(folder / f"{d}_idx.png")))
        body, lab, keep = core.lakes(core.water(m, n, r, th) & ok & zone, max(1, int(th["min_lake_m2"] / a)), th["min_width_px"])
        got.append((d, body, ok, max((int((lab == k).sum()) for k in keep), default=0)))
    out = {}
    for i, (d, body, ok, big) in enumerate(got):
        near = np.zeros(zone.shape, bool)
        for e, other, _, _ in got:
            if abs((dt.date.fromisoformat(e) - dt.date.fromisoformat(d)).days) <= 45:
                near |= other
        near |= nd.binary_dilation(body, core.BOX, iterations=3) & zone        # 緊貼湖岸的陰影也可能是水
        area, hid = int(body.sum()) * a, int((near & ~ok).sum()) * a
        out[d] = {"area_m2": area, "largest_m2": big * a, "hidden_m2": hid,
                  "visible": round(float(ok[zone].mean()), 3) if zone.any() else 0}
        if d in bad:
            out[d]["bad"] = bad[d]
        out[d]["solid"] = d not in bad and (area > 0 or out[d]["visible"] >= th["solid_visible"]) and hid <= .2 * (area + hid)
    seen = np.zeros(zone.shape, np.int16)
    for d, body, _, _ in got:
        if d >= since and d not in bad:           # 部分被遮的影像，看得到的水面仍然算數
            seen += body
    return out, seen >= min(2, seen.max(initial=1))


def status_of(scenes, th, today):
    """和前三期可靠影像的中位數比較，判斷最新狀態。"""
    good = [s for s in scenes if s["solid"]]
    if not good:
        return {"code": "none", "text": "尚無可靠影像"}
    last, past = good[-1], good[:-1][-3:]
    age = (today - dt.date.fromisoformat(last["date"])).days
    base = float(np.median([s["area_m2"] for s in past])) if past else None
    step = max(th["alert_m2"], .3 * (base or 0)); v = last["area_m2"]
    if base is None:
        code, text = "first", "只有一期可靠影像"
    elif v == 0:
        code, text = ("gone", "水體消失") if base >= step else ("dry", "未見水體")
    elif base == 0:
        code, text = "new", "新出現水體"
    elif v - base >= step:
        code, text = "grow", "水面擴大"
    elif base - v >= step:
        code, text = "shrink", "水面縮小"
    else:
        code, text = "steady", "水面穩定"
    return {"code": code, "text": text, "date": last["date"], "area_m2": v, "base_m2": base, "age_days": age, "stale": age > 30}


def cross_check(scenes, echo):
    """光學幾乎沒看到水、前後 12 天內的雷達卻多半有三倍以上水面時，那一期光學不算可靠。"""
    for s in scenes:
        near = [r["area_m2"] for r in echo if r["area_m2"] is not None and abs((dt.date.fromisoformat(r["date"]) - dt.date.fromisoformat(s["date"])).days) <= 12]
        if len(near) >= 2 and np.median(near) >= max(2e4, 3 * s["area_m2"]):
            s["solid"], s["conflict"] = False, float(np.median(near))


def best_status(scenes, echo, th, today):
    """光學確認過湖面範圍的湖區，以較新、不受雲和山影影響的雷達判斷現況；其餘用光學。"""
    usable = [{"date": r["date"], "area_m2": r["area_m2"] if r["area_m2"] >= th["min_lake_m2"] else 0, "solid": True} for r in echo if r["area_m2"] is not None]
    a, b = status_of(scenes, th, today), status_of(usable, th, today) if usable else None
    if b and th.get("status_by") != "光學" and (not a.get("date") or b["date"] >= a["date"]):
        return {**b, "by": "雷達"}
    return {**a, "by": "光學"}


def update_site(site, cfg, out, start, end, find=source.search, reader=source.read_asset, dem=source.read_dem, rfind=radar.search, rread=radar.read_band):
    th = {**cfg, **site.get("settings", {})}
    folder = out / site["id"]; folder.mkdir(parents=True, exist_ok=True); mf = folder / "site.json"
    g = core.grid_for(site["bbox"])
    old = json.loads(mf.read_text("utf-8")) if mf.exists() else {}
    if old.get("grid") != g or old.get("method") != METHOD:
        old = {}
        for f in folder.glob("20*_*"):
            f.unlink()
    checked, held = old.get("checked", {}), {s["date"] for s in old.get("scenes", [])}
    land = Ground(g, dem, th["site_rel_m"], level=site.get("level"))
    zone = land.valley & focus_mask(g, site["point"], site["radius_m"])
    keep = nd.binary_dilation(zone, core.BOX, iterations=10)
    days = find(site["bbox"], start.isoformat(), end.isoformat(), th["max_tile_cloud"])

    def look(d):
        """只讀雲分類圖，先知道湖區看得到多少。"""
        try:
            scl, seen = source.mosaic(days[d], "scl", g, reader, True)
            return d, round(float((seen & ~core.clouded(scl, seen) & ~land.shade(source.sun(days[d])))[zone].mean()), 3)
        except Exception as e:
            print(f"  {d} 雲量讀取失敗，下次重試：{type(e).__name__}"); return d, None
    new = [d for d in days if d not in checked]
    for s in {source.sun(days[d]) for d in new}:       # 陰影先算好，避免多執行緒重複計算
        land.shade(s)
    with ThreadPoolExecutor(8) as pool:
        checked.update({d: v for d, v in pool.map(look, new) if v is not None})

    def take(d):
        try:
            scl, seen = source.mosaic(days[d], "scl", g, reader, True); b = {}
            with ThreadPoolExecutor(5) as pool:
                for name, (v, m) in zip(BANDS, pool.map(lambda n: source.mosaic(days[d], n, g, reader), BANDS)):
                    b[name] = v; seen = seen & m
        except Exception as e:
            print(f"  {d} 讀取失敗，下次重試：{type(e).__name__} {e}"); return False
        v = core.indices(b["green"], b["red"], b["nir"], b["swir16"])
        img = core.encode(*v, core.clouded(scl, seen) & ~core.plain_water(*v, b["green"]), land.shade(source.sun(days[d])), seen)
        img[~keep] = 0                          # 只留分析範圍附近，控制網站容量
        Image.fromarray(img).save(folder / f"{d}_idx.png", optimize=True)
        rgb_image(b["red"], b["green"], b["blue"]).save(folder / f"{d}_rgb.jpg", quality=72)
        return True

    # 每週一張：同週有更清楚的就換掉
    by_week = {}
    for d, v in checked.items():
        by_week.setdefault(week_of(d), []).append((v, d))
    for w, cand in sorted(by_week.items()):
        for v, d in sorted(cand, reverse=True):
            if v < th["min_visible"] or d in held:
                break
            if d in days and take(d):
                held = {h for h in held if week_of(h) != w} | {d}; break
    first = (end - dt.timedelta(days=th["history_days"])).isoformat()
    held = sorted(d for d in held if d >= first)
    for f in folder.glob("20*_*"):
        if f.name[:10] not in held:
            f.unlink()
    m, seen = measure(folder, held, zone, th, off_target(folder, held), site.get("period", [""])[0])
    scenes = [{"date": d, "week": week_of(d), **m[d]} for d in held]
    at = {s["week"]: s["date"] for s in scenes}
    table = [{"week": w, "start": d, "date": at.get(w), "tries": len(by_week.get(w, [])),
              "best": max((v for v, _ in by_week.get(w, [])), default=None)} for w, d in weeks(dt.date.fromisoformat(first), end)]
    echo = old.get("radar", [])
    if rfind and site.get("period"):
        since = dt.date.fromisoformat(first) if not echo else max(start, dt.date.fromisoformat(first))
        # seen：成湖後至少兩期光學影像都看到的水面（只看到一期時就用那一期）
        try:
            echo = radar.update(site, th, out, g, zone, seen, since, end, echo, rfind, rread)
        except Exception as e:
            print(f"  雷達更新失敗，光學結果不受影響：{type(e).__name__} {str(e)[:120]}")
    if th.get("status_by") != "光學":
        cross_check(scenes, echo)
    Image.fromarray((zone * 255).astype(np.uint8)).save(folder / "zone.png")
    meta = {**{k: site[k] for k in PUBLIC if k in site}, "grid": g, "method": METHOD, "zone_m2": int(zone.sum()) * 100,
            "scenes": scenes, "radar": echo, "weeks": table, "status": best_status(scenes, echo, th, end),
            "checked": {d: v for d, v in checked.items() if d >= first}}
    mf.write_text(json.dumps(meta, ensure_ascii=False), "utf-8")
    print(f"  {len(held)} 週有影像，{sum(s['solid'] for s in scenes)} 週可靠；雷達 {len(echo)} 景；{meta['status']['text']}")
    return meta


def write_index(conf, out, demo=False, now=None):
    rows = []
    for s in conf["sites"]:
        f = out / s["id"] / "site.json"
        m = json.loads(f.read_text("utf-8")) if f.exists() else {}
        sc = m.get("scenes", []); sc = [q for q in sc if q["solid"]] + [q for q in m.get("radar", []) if q["area_m2"]]
        rows.append({**{k: s[k] for k in PUBLIC if k in s}, **{k: s.get("settings", {}).get(k, conf["settings"][k]) for k in ("min_lake_m2", "min_width_px")}, "count": len(m.get("scenes", [])), "radar": len(m.get("radar", [])), "status": m.get("status"),
                     "peak": max(({"date": q["date"], "area_m2": q["area_m2"]} for q in sc), key=lambda q: q["area_m2"], default=None)})
    now = now or dt.datetime.now(dt.timezone.utc)
    (out / "index.json").write_text(json.dumps({"demo": demo, "generated": now.isoformat(timespec="minutes"),
                                                "settings": conf["settings"], "sites": rows}, ensure_ascii=False, indent=1), "utf-8")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--out", type=pathlib.Path, default=HERE.parent / "data")
    p.add_argument("--site", default=""); p.add_argument("--days", type=int)
    a = p.parse_args(); conf = json.loads((HERE / "sites.json").read_text("utf-8"))
    end = dt.datetime.now(dt.timezone.utc).date(); failed = []
    todo = [s for s in conf["sites"] if a.site in ("", s["id"])]
    if not todo:
        raise SystemExit(f"沒有這個湖區：{a.site}")
    a.out.mkdir(parents=True, exist_ok=True)
    for s in todo:
        print(s["name"], flush=True)
        try:
            f = a.out / s["id"] / "site.json"                 # 已有三年資料時只查近兩個月
            days = a.days or (60 if f.exists() and json.loads(f.read_text("utf-8")).get("method") == METHOD
                              and json.loads(f.read_text("utf-8")).get("grid") == core.grid_for(s["bbox"]) else conf["settings"]["history_days"])
            update_site(s, conf["settings"], a.out, end - dt.timedelta(days=days), end)
        except Exception:
            import traceback; traceback.print_exc(); failed.append(s["name"])
    write_index(conf, a.out)
    if len(failed) == len(todo):
        raise SystemExit("所有湖區都更新失敗")


if __name__ == "__main__":
    main()
