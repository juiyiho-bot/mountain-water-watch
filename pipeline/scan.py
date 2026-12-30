"""全臺山區掃描：20 公尺網格，找出過去三年「原本不是水、後來連續兩次晴空都是水」的地方。

python pipeline/scan.py --out data [--cell c1210_236] [--minutes 240]
每格的歷次判釋存在 data/state/，之後每週只讀新影像。時間到就先存檔，下次從最舊的格子接著做。
"""
import argparse, datetime as dt, json, math, pathlib, time
from concurrent.futures import ThreadPoolExecutor
import numpy as np
from PIL import Image
from scipy import ndimage as nd
import core, source, track

METHOD = 1
STEP, WEST, SOUTH, EAST, NORTH = .2, 120.4, 22.0, 122.0, 25.4
BANDS = ("green", "red", "nir", "swir16")


def cells():
    for j in range(round((NORTH - SOUTH) / STEP)):
        for i in range(round((EAST - WEST) / STEP)):
            w, s = round(WEST + i * STEP, 1), round(SOUTH + j * STEP, 1)
            yield f"c{round(w * 10)}_{round(s * 10)}", [w, s, round(w + STEP, 1), round(s + STEP, 1)]


def load_state(f):
    if not f.exists():
        return {}
    z = np.load(f)
    if int(z["method"]) != METHOD:
        return {}
    n = int(z["n"])
    un = lambda a: np.unpackbits(a, axis=1, count=n).astype(bool)
    return {"dates": [str(d) for d in z["dates"]], "valid": un(z["valid"]), "water": un(z["water"]), "n": n, "tried": {str(d) for d in z["tried"]}}


def save_state(f, dates, valid, wet, n, tried):
    f.parent.mkdir(parents=True, exist_ok=True); tmp = f.with_suffix(".tmp.npz")
    np.savez_compressed(tmp, method=METHOD, n=n, dates=np.array(dates, "U10"), tried=np.array(sorted(tried), "U10"),
                        valid=np.packbits(valid, axis=1), water=np.packbits(wet, axis=1))
    tmp.replace(f)


def detect(dates, valid, wet, spot, shape, cfg, since, lasting=None):
    """逐日走過歷次觀測，回傳事件。spot 是谷底像元在格網裡的一維位置。
    新水體像元：最近兩次有效觀測都是水，而且開始積水前一年內水面比例不到一成（至少四次觀測）。"""
    n = len(spot); day = np.array([dt.date.fromisoformat(d).toordinal() for d in dates])
    run = np.zeros(n, np.int16); seen_at = np.zeros(n, np.int32); fresh = np.zeros(n, bool)
    cn, cw = np.zeros(n, np.int32), np.zeros(n, np.int32); tail = 0
    min_px, a = int(cfg["scan_min_m2"] / 400), 400.0
    grid = lambda v: (lambda m: (m.__setitem__(spot, v), m.reshape(shape))[1])(np.zeros(shape[0] * shape[1], bool))
    events = []

    def link(d, mask, sure):
        body, lab, keep = core.lakes(mask, min_px)
        for k in keep:
            m = lab == k; hit = [e for e in events if (e["mask"] & m).any()]
            if hit:
                e = hit[0]
                for o in hit[1:]:                       # 兩塊水面連成一片
                    e["mask"] |= o["mask"]; e["series"] += o["series"]; e["first"] = min(e["first"], o["first"]); events[:] = [q for q in events if q is not o]
                e["mask"] |= m; e["sure"] |= sure
            else:
                e = {"mask": m.copy(), "first": d, "series": [], "sure": sure, "old": False}; events.append(e)
            e["series"].append([d, int(m.sum()) * a])
            if (nd.binary_dilation(m, core.BOX, iterations=3) & steady).any():
                e["old"] = True
    for t, d in enumerate(dates):
        while day[t] - day[tail] > 365:
            cn -= valid[tail]; cw -= wet[tail] & valid[tail]; tail += 1
        v, w = valid[t], wet[t] & valid[t]
        begin = w & (run == 0)
        fresh[begin] = (cn[begin] >= 4) & (cw[begin] <= .1 * cn[begin])
        run[w] += 1; run[v & ~w] = 0; seen_at[v] = day[t]; cn += v; cw += w
        if d < since or v.mean() < .05:
            continue
        steady = grid((cn >= 4) & (cw >= .5 * cn) & ~fresh)
        if lasting is not None:                                # 幾個月前才形成的湖不算既有水體
            steady &= lasting
        recent = fresh & (day[t] - seen_at <= 75)
        link(d, grid(recent & (run >= 2)), True)
        if t == len(dates) - 1 or day[-1] - day[t] <= 20:     # 最新影像只看到一次的，列為待複驗
            link(d, grid(recent & (run >= 1)), False)
    for e in events:
        by = {}
        for d, v in e["series"]:
            by[d] = max(v, by.get(d, 0))
        e["series"] = [[d, by[d]] for d in sorted(by)]
        px = e["mask"].ravel()[spot]; ok = seen_at[px] > 0
        e["now"] = float((run[px][ok] > 0).mean()) if ok.any() else 0
        e["seen"] = dt.date.fromordinal(int(np.median(seen_at[px]))).isoformat()
        e["share"] = valid[:, px].mean(1)
    return events


def describe(e, cid, g, sites, occ):
    m = e["mask"]; width = 2 * float(nd.distance_transform_edt(np.pad(m, 1)).max()) * g["px_m"]
    ys, xs = np.nonzero(m); k = int(np.argmin((xs - xs.mean()) ** 2 + (ys - ys.mean()) ** 2))
    lon, lat = core.px_ll(g, xs[k], ys[k]); peak = max(e["series"], key=lambda q: q[1])
    known = next((s["id"] for s in sites if math.hypot((s["point"][0] - lon) * 101.8, (s["point"][1] - lat) * 110.9) * 1000 <= s["radius_m"]), None)
    bed = float((occ[m] >= 2).mean())                         # 1984–2021 年就出現過水面的比例
    kind = "channel" if width < 85 or bed >= .3 else "expand" if e["old"] else "new"
    return {"id": f"{cid}-{e['first'].replace('-', '')}-{round(lon * 1e4) % 10000:04d}{round(lat * 1e4) % 10000:04d}", "cell": cid,
            "lon": round(lon, 5), "lat": round(lat, 5), "kind": kind, "known": known, "first": e["first"], "last": e["series"][-1][0],
            "seen": e["seen"], "active": e["now"] >= .3, "sure": bool(e["sure"]), "peak": peak, "width_m": round(width), "bed": round(bed, 2), "series": e["series"]}


def scan_cell(cid, bbox, cfg, out, sites, start, end, find=source.search, reader=source.read_asset, dem=source.read_dem, chips=True, occurrence=source.read_occurrence):
    f = out / "state" / f"{cid}.npz"; g = core.grid_for(bbox, 20.0); shape = (g["h"], g["w"])
    skip = out / "state" / f"{cid}.flat"
    if skip.exists() and skip.read_text() == str(METHOD):
        return None
    land = track.Ground(g, dem, cfg["scan_rel_m"], relief=cfg["relief_m"]); spot = np.flatnonzero(land.valley)
    if len(spot) < .01 * shape[0] * shape[1]:                   # 平原或海面
        skip.parent.mkdir(parents=True, exist_ok=True); skip.write_text(str(METHOD)); return None
    occ = occurrence(g); still = core.standing(occ, 20.0); wide = nd.label(still, core.BOX)[0]
    pools = [{"lon": round(lo, 4), "lat": round(la, 4), "area_m2": int((wide == k).sum()) * 400}
             for k, (r, c) in enumerate(nd.center_of_mass(still, wide, range(1, wide.max() + 1)), 1) for lo, la in [core.px_ll(g, c, r)]] if still.any() else []
    old = load_state(f)
    if old.get("n") != len(spot):
        old = {}
    tried = old.get("tried", set())
    if old.get("dates"):
        start = max(start, dt.date.fromisoformat(old["dates"][-1]) - dt.timedelta(days=45))
    days = find(bbox, start.isoformat(), end.isoformat(), cfg["max_tile_cloud"]); todo = [d for d in days if d not in tried]
    for s in {source.sun(days[d]) for d in todo}:
        land.shade(s)

    def read(d):
        try:
            scl, seen = source.mosaic(days[d], "scl", g, reader, True)
            lit = seen & ~land.shade(source.sun(days[d])); fog = core.clouded(scl, seen); ok = lit & ~fog
            if ok.ravel()[spot].mean() < .1:
                return d, None, None
            b = {}
            for name in BANDS:
                b[name], m = source.mosaic(days[d], name, g, reader); lit &= m
            v = core.indices(*(b[n] for n in BANDS)); w = core.water(*v, cfg); ok = lit & ~(fog & ~core.plain_water(*v, b["green"]))
            return d, ok.ravel()[spot], w.ravel()[spot]
        except Exception as e:
            print(f"  {cid} {d} 讀取失敗，下次重試：{type(e).__name__}"); return d, "retry", None
    rows = dict(zip(old.get("dates", []), zip(old.get("valid", []), old.get("water", []))))
    with ThreadPoolExecutor(8) as pool:
        for d, v, w in pool.map(read, todo):
            if isinstance(v, str):
                continue
            tried.add(d)
            if v is not None:
                rows[d] = (v, w)
    first = (end - dt.timedelta(days=cfg["history_days"] + cfg["lead_days"])).isoformat()
    dates = sorted(d for d in rows if d >= first); tried = {d for d in tried if d >= first}
    if not dates:
        return {"id": cid, "bbox": bbox, "obs": 0, "last": None, "events": [], "pools": pools}
    valid, wet = np.array([rows[d][0] for d in dates]), np.array([rows[d][1] for d in dates])
    save_state(f, dates, valid, wet, len(spot), tried)
    wet = wet & ~still.ravel()[spot]                            # 水庫與天然湖不列入
    raw = detect(dates, valid, wet, spot, shape, cfg, (end - dt.timedelta(days=cfg["history_days"])).isoformat(), occ >= 10)
    events = []
    for e in raw:
        d = describe(e, cid, g, sites, occ); clear = [q for q, s in zip(dates, e["share"]) if s >= .9]
        d["before"] = next((q for q in reversed(clear) if q < d["first"] and (dt.date.fromisoformat(d["first"]) - dt.date.fromisoformat(q)).days >= 10), None)
        size = dict(map(tuple, d["series"])); d["after"] = max((q for q in clear if q in size), key=lambda q: size[q], default=d["peak"][0])
        events.append(d)
    if chips:
        for d in sorted((d for d in events if d["kind"] != "channel"), key=lambda d: -d["peak"][1])[:12]:
            chip(d, out, find, reader)
    return {"id": cid, "bbox": bbox, "obs": len(dates), "last": dates[-1], "events": events, "pools": pools}


def chip(d, out, find, reader, half=.012):
    """事件前後的自然色小圖（約 2.5 公里見方），方便人工判斷。"""
    bbox = [d["lon"] - half, d["lat"] - half, d["lon"] + half, d["lat"] + half]; g = core.grid_for(bbox)
    folder = out / "chips"; folder.mkdir(parents=True, exist_ok=True); d["chips"] = {}
    for k in ("before", "after"):
        if not d[k]:
            continue
        p = folder / f"{d['id']}_{d[k]}.jpg"
        if not p.exists():
            try:
                items = find(bbox, d[k], d[k], 101)[d[k]]
                track.rgb_image(*(source.mosaic(items, n, g, reader)[0] for n in ("red", "green", "blue"))).save(p, quality=80)
            except Exception as e:
                print(f"  小圖失敗 {d['id']} {k}：{type(e).__name__}"); continue
        d["chips"][k] = p.name


def on_land(lon, lat, rings):
    hit = False
    for r in rings:
        for (x0, y0), (x1, y1) in zip(r, r[1:] + r[:1]):
            if (y0 > lat) != (y1 > lat) and lon < (x1 - x0) * (lat - y0) / (y1 - y0) + x0:
                hit = not hit
    return hit


def tidy(rows, end):
    """所有格子一起整理：去掉海面，標出短暫水面和人工初判。"""
    here = pathlib.Path(__file__).parent; rings = json.loads((here.parent / "web/taiwan.json").read_text("utf-8")); seen = json.loads((here / "reviewed.json").read_text("utf-8"))
    for c in rows:
        c["pools"] = [p for p in c.get("pools", []) if p["area_m2"] < 3e7 and on_land(p["lon"], p["lat"], rings)]
        for e in c["events"]:
            # 看到不滿三次、而且 40 天內沒有再出現：多半是雨後的濕河床或雲影
            e["brief"] = len(e["series"]) < 3 and (end - dt.date.fromisoformat(e["last"])).days > 40
            e["review"] = seen.get(e["id"])


def write_scan(out, results, end, cfg):
    f = out / "scan.json"; old = {c["id"]: c for c in (json.loads(f.read_text("utf-8"))["cells"] if f.exists() else [])}
    old.update({r["id"]: r for r in results}); rows = [old[k] for k in sorted(old)]
    tidy(rows, end)
    used = {n for c in rows for e in c["events"] for n in e.get("chips", {}).values()}
    for p in (out / "chips").glob("*.jpg"):
        if p.name not in used:
            p.unlink()
    f.write_text(json.dumps({"end": end.isoformat(), "start": (end - dt.timedelta(days=cfg["history_days"])).isoformat(), "cells": rows}, ensure_ascii=False), "utf-8")


def main():
    p = argparse.ArgumentParser(); here = pathlib.Path(__file__).parent
    p.add_argument("--out", type=pathlib.Path, default=here.parent / "data")
    p.add_argument("--cell", default=""); p.add_argument("--minutes", type=float, default=240)
    a = p.parse_args(); conf = json.loads((here / "sites.json").read_text("utf-8")); cfg = conf["settings"]
    end = dt.datetime.now(dt.timezone.utc).date(); start = end - dt.timedelta(days=cfg["history_days"] + cfg["lead_days"]); t0 = time.time()
    f = a.out / "scan.json"; done = {c["id"]: c["last"] or "" for c in (json.loads(f.read_text("utf-8"))["cells"] if f.exists() else [])}
    if f.exists():
        write_scan(a.out, [], end, cfg)
    todo = sorted((c for c in cells() if a.cell in ("", c[0])), key=lambda c: done.get(c[0], "")); results, bad = [], 0
    for i, (cid, bbox) in enumerate(todo):
        if time.time() - t0 > a.minutes * 60:
            print(f"時間到，還有 {len(todo) - i} 格留待下次"); break
        try:
            r = scan_cell(cid, bbox, cfg, a.out, conf["sites"], start, end)
        except Exception:
            import traceback; traceback.print_exc(); bad += 1; continue
        if r:
            results.append(r); write_scan(a.out, results, end, cfg)
            print(f"{cid} {r['obs']} 期，{len(r['events'])} 件，累計 {(time.time() - t0) / 60:.0f} 分", flush=True)
    if bad and not results:
        raise SystemExit("全部失敗")


if __name__ == "__main__":
    main()
