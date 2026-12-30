import datetime as dt, json, pathlib, sys, tempfile
import numpy as np
sys.path.insert(0, str(pathlib.Path(__file__).parent))
import world
import core, scan, source, track
CONF = json.loads((track.HERE / "sites.json").read_text("utf-8")); CFG = CONF["settings"]
SITE = {"id": "t", "name": "t", "area": "", "point": list(world.CENTER), "exact": True, "radius_m": 2600, "bbox": [121.172, 23.478, 121.228, 23.522], "note": "", "source": "", "marks": []}


def every(start, end, step, cloud=0):
    a, b = dt.date.fromisoformat(start), dt.date.fromisoformat(end)
    return {(a + dt.timedelta(days=i)).isoformat(): cloud for i in range(0, (b - a).days + 1, step)}


def truth(d, bbox=SITE["bbox"], ground=10.0):
    g = core.grid_for(bbox, ground); return float(world.lake(*world.local(g), d).sum()) * ground ** 2


def test_roundtrip():
    v = np.linspace(-.9, .9, 200)[None]; no = np.zeros(v.shape, bool)
    m, n, r, ok = core.decode(core.encode(v, v, np.abs(v) / 2, no, no, ~no))
    assert ok.all() and abs(m - v).max() < .0041 and abs(n - v).max() < .0041 and abs(r - np.abs(v) / 2).max() < .0011


def test_shade_length():
    # 100 公尺高的牆，太陽在正東、高度角 45 度：影子向西約 100 公尺
    z = np.zeros((40, 80), "float32"); z[:, 50] = 100; s = core.cast_shade(z, 10, 90, 45)
    x = np.flatnonzero(s[20]); assert 38 <= x.min() <= 41 and x.max() <= 51, x
    s = core.cast_shade(z.T.copy(), 10, 180, 45)                           # 太陽在正南：影子向北
    y = np.flatnonzero(s[:, 20]); assert 38 <= y.min() <= 41 and y.max() <= 51, y


def test_lakes_ignore_streams():
    m = np.zeros((60, 60), bool); m[30, :] = m[31, :] = True; m[10:20, 10:22] = True; m[50:53, 50:53] = True
    body, _, keep = core.lakes(m, 30); assert len(keep) == 1 and body.sum() == 120


def test_false_cloud_shadow():
    s = np.full((50, 50), 5); s[:20] = 3; full = s > 0
    assert not core.clouded(s, full).any()
    s[30:40] = 9; assert core.clouded(s, full).sum() == 50 * 30


def test_search_pages_and_offsets():
    def it(i, d, c, **p): return {"id": i, "properties": {"datetime": d + "T02:31:00Z", "eo:cloud_cover": c, **p}, "assets": {"red": {"raster:bands": [{"offset": -.1}]}}}
    def fetch(u):
        if u == "next": return {"features": [it("c", "2026-12-10", 10)], "links": []}
        if "c1-l2a" in u: return {"features": [it("a", "2026-12-15", 45), it("b", "2026-12-15", 47), it("x", "2026-12-20", 97)], "links": [{"rel": "next", "href": "next"}]}
        return {"features": [it("old", "2026-12-15", 1, **{"earthsearch:boa_offset_applied": True}), it("fill", "2023-03-01", 5, **{"earthsearch:boa_offset_applied": True}),
                             it("bad", "2023-03-06", 5, **{"s2:processing_baseline": "05.09"})], "links": []}
    r = source.search([0, 0, 1, 1], "2023-01-01", "2026-12-24", 60, fetch)
    assert {k: [i["id"] for i in v] for k, v in r.items()} == {"2023-03-01": ["fill"], "2026-12-10": ["c"], "2026-12-15": ["a", "b"]}
    assert r["2023-03-01"][0]["assets"]["red"]["raster:bands"][0]["offset"] == 0


def run_site(days, start, end, out):
    w = world.World(days)
    return track.update_site(SITE, CFG, out, dt.date.fromisoformat(start), dt.date.fromisoformat(end), w.find, w.read, w.dem, None)


def test_track_lake():
    with tempfile.TemporaryDirectory() as t:
        t = pathlib.Path(t); days = every("2025-06-02", "2025-10-20", 5); days["2025-08-11"] = .97
        days["2025-09-06"] = .45
        m = run_site(days, "2025-06-01", "2025-10-20", t); s = {q["date"]: q for q in m["scenes"]}
        assert len({q["week"] for q in m["scenes"]}) == len(m["scenes"])                      # 一週最多一張
        assert "2025-08-11" not in s and m["checked"]["2025-08-11"] < .1                       # 全雲不採用
        assert all(q["area_m2"] == 0 for d, q in s.items() if d < "2025-07-18"), s            # 形成前沒有假水體
        for d, q in s.items():
            if d > "2025-07-29" and q["solid"]:
                assert .8 < q["area_m2"] / truth(d) < 1.1, (d, q, truth(d))
                print(f"    {d} 判釋 {q['area_m2'] / 1e4:.1f}、實際 {truth(d) / 1e4:.1f} 公頃，可能遮住 {q['hidden_m2'] / 1e4:.1f}")
        n = {f.name for f in (t / "t").glob("*_idx.png")}
        before = len(n); days2 = {**days, "2025-10-22": 0}; seen = []
        w = world.World(days2); rd = lambda a, g, c=False: (seen.append(a[0]), w.read(a, g, c))[1]
        m2 = track.update_site(SITE, CFG, t, dt.date(2025, 8, 21), dt.date(2025, 10, 23), w.find, rd, w.dem, None)
        assert set(seen) == {"2025-10-22"} and len(m2["scenes"]) in (before, before + 1)       # 只讀新影像


dry = lambda g: np.zeros((g["h"], g["w"]), np.uint8)


def test_standing_water():
    o = np.zeros((200, 200), np.uint8); o[50:90, 50:90] = 95; o[50:90, 90:100] = 15      # 水庫與漲退帶
    o[150:153, :] = 80; o[20:23, 20:23] = 90; o[120:140, 120:140] = 30                    # 窄河、小池、短暫積水
    m = core.standing(o, 20.0); assert m[70, 70] and m[70, 97] and not m[151].any() and not m[21, 21] and not m[130, 130]


def test_radar():
    """有雲也看得到；一直都暗的地方不算水；沒有光學確認時不給面積。"""
    import radar
    rng = np.random.default_rng(4); w = world.World({}); g = core.grid_for(SITE["bbox"])
    zone = track.Ground(g, w.dem, 200).valley & track.focus_mask(g, SITE["point"], 2600); site = {**SITE, "period": ["2025-07-20", None]}
    days = sorted(every("2025-01-05", "2025-10-20", 12))
    find = lambda bb, a, b: {(d, "105d", "S1A"): [{"id": "S1A" + d, "d": d}] for d in days if a <= d <= b}
    def read(it, band, gg):
        x, y = world.local(gg); v = np.where(np.abs(y + 900) < 80, .008, .18 if band == "vv" else .05)       # 固定的暗帶＝雷達陰影
        v = np.where(world.lake(x, y, it["d"]), .02 if band == "vv" else .006, v); return (v * rng.gamma(4.4, 1 / 4.4, v.shape)).astype("float32")
    foot = world.lake(*world.local(g), "2025-09-19") & zone
    with tempfile.TemporaryDirectory() as t:
        t = pathlib.Path(t); (t / "t").mkdir(); a = (dt.date(2025, 5, 1), dt.date(2025, 10, 20))
        r = radar.update(site, CFG, t, g, zone, foot, *a, [], find, read)
        for q in r:
            real = float((world.lake(*world.local(g), q["date"]) & zone).sum()) * 100
            assert q["area_m2"] == 0 if q["date"] < "2025-07-18" else abs(q["area_m2"] - real) < .15 * real + 6000, (q, real)
        n = []; again = radar.update(site, CFG, t, g, zone, foot * False, *a, r, find, lambda *k: n.append(k))
        assert not n and len(again) == len(r) and all(q["area_m2"] is None for q in again)


def test_status():
    f = lambda *a: track.status_of([{"date": f"2026-01-{i + 1:02d}", "area_m2": v, "solid": True} for i, v in enumerate(a)], CFG, dt.date(2026, 1, 20))["code"]
    assert [f(0, 0, 0, 0), f(0, 0, 0, 5e4), f(5e4, 5e4, 5e4, 9e4), f(9e4, 9e4, 9e4, 2e4), f(9e4, 9e4, 0), f(9e4, 9.1e4, 9e4)] == ["dry", "new", "grow", "shrink", "gone", "steady"]


def test_cross_check():
    s = [{"date": "2026-08-07", "area_m2": 0.0, "solid": True}, {"date": "2026-09-11", "area_m2": 9.6e4, "solid": True}]
    track.cross_check(s, [{"date": d, "area_m2": 1e5} for d in ("2026-08-03", "2026-08-09", "2026-09-05", "2026-09-17")])
    assert [q["solid"] for q in s] == [False, True] and s[0]["conflict"] == 1e5


def test_scan_finds_lake_once():
    bbox = [121.15, 23.45, 121.25, 23.55]; days = every("2024-09-01", "2026-04-20", 14); days["2025-08-17"] = .6
    w = world.World(days)
    with tempfile.TemporaryDirectory() as t:
        r = scan.scan_cell("c0", bbox, CFG, pathlib.Path(t), [], dt.date(2024, 9, 1), dt.date(2026, 4, 20), w.find, w.read, w.dem, occurrence=dry)
        ev = [e for e in r["events"] if e["kind"] != "channel"]
        assert len(ev) == 1, [(e["first"], e["lon"], e["lat"], e["peak"], e["kind"], e["width_m"]) for e in r["events"]]
        e = ev[0]; assert "2025-07-26" <= e["first"] <= "2025-08-25" and not e["active"] and e["sure"] and e["kind"] == "new", e
        assert .5 < e["peak"][1] / truth(e["peak"][0], bbox, 20.0) < 1.05, (e["peak"], truth(e["peak"][0], bbox, 20.0))
        assert e["before"] < e["first"] and set(e["chips"]) == {"before", "after"}
        n = []; rd = lambda a, g, c=False: (n.append(a[0]), w.read(a, g, c))[1]
        r2 = scan.scan_cell("c0", bbox, CFG, pathlib.Path(t), [], dt.date(2024, 9, 1), dt.date(2026, 4, 20), w.find, rd, w.dem, occurrence=dry)
        assert not n and [e["id"] for e in r2["events"]] == [e["id"] for e in r["events"]]      # 狀態檔可續用


def test_scan_reservoir_and_pending():
    shape = (60, 60); spot = np.arange(3600); days = sorted(every("2024-01-01", "2026-06-01", 10)); n = len(days)
    wet = np.zeros((n, 60, 60), bool); wet[:, 5:20, 5:20] = True                            # 水庫
    late = [i for i, d in enumerate(days) if d >= "2026-01-01"]; wet[late, 5:20, 20:30] = True   # 水庫擴張
    wet[-1, 40:50, 40:50] = True                                                             # 最新一期才出現
    wet[[i for i, d in enumerate(days) if d[5:7] in ("06", "07", "08")], 30:38, 5:15] = True  # 每年夏天都有水
    ev = scan.detect(days, np.ones((n, 3600), bool), wet.reshape(n, -1), spot, shape, CFG, "2025-01-01")
    k = {(e["old"], e["sure"]): e["first"] for e in ev}
    assert k == {(True, True): days[late[1]], (False, False): days[-1]}, [(e["first"], e["old"], e["sure"], int(e["mask"].sum())) for e in ev]


def test_scan_merges_two_pools():
    """先是兩塊分開的水面，後來連成一片：要合併成一件，而且不能當掉。"""
    days = sorted(every("2024-01-01", "2026-06-01", 10)); n = len(days); wet = np.zeros((n, 60, 60), bool)
    a, b = ([i for i, d in enumerate(days) if d >= q] for q in ("2025-09-01", "2026-02-01"))
    wet[a, 10:20, 5:15] = True; wet[a, 10:20, 25:35] = True; wet[b, 10:20, 5:35] = True
    ev = scan.detect(days, np.ones((n, 3600), bool), wet.reshape(n, -1), np.arange(3600), (60, 60), CFG, "2025-01-01")
    assert len(ev) == 1 and ev[0]["first"] == days[a[1]] and ev[0]["series"][-1][1] == 300 * 400, [(e["first"], e["series"][-1]) for e in ev]


def test_tidy():
    ev = lambda i, last, n: {"id": i, "last": last, "series": [["d", 1]] * n}
    c = [{"pools": [{"lon": 120.91, "lat": 23.86, "area_m2": 9e6}, {"lon": 121.70, "lat": 23.9, "area_m2": 9e6}], "events": [ev("a", "2026-01-01", 2), ev("b", "2026-12-20", 1), ev("c", "2026-01-01", 5)]}]
    scan.tidy(c, dt.date(2026, 12, 30)); assert [p["lon"] for p in c[0]["pools"]] == [120.91] and [e["brief"] for e in c[0]["events"]] == [True, False, False]


def test_config():
    s = CONF["sites"]; assert len({q["id"] for q in s}) == len(s)
    for q in s:
        w, so, e, n = q["bbox"]; assert 120 < w < q["point"][0] < e < 122 and 21.9 < so < q["point"][1] < n < 25.4, q["id"]
        g = core.grid_for(q["bbox"]); assert g["w"] * g["h"] < 2.2e6


if __name__ == "__main__":
    import time
    for k, f in list(globals().items()):
        if k.startswith("test_") and (len(sys.argv) < 2 or sys.argv[1] in k):
            t = time.time(); f(); print(f"ok {k} {time.time() - t:.1f}s", flush=True)
