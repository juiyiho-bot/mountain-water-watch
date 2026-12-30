"""Sentinel-1 雷達輔助：看得穿雲和山影，補光學影像的空窗。

用 Microsoft Planetary Computer 的 RTC 產品（已做地形輻射校正，免帳號）。每顆衛星、每條軌道各自和成湖前的
中位數影像比較，只認「變得又暗又平滑」的地方；一直都暗的雷達陰影因此不會被當成水。
門檻以 2025 年馬太鞍溪調校、用 2026 年萬里溪檢驗。
"""
import datetime as dt, time, urllib.parse, warnings
import numpy as np
from concurrent.futures import ThreadPoolExecutor
from PIL import Image
from scipy import ndimage as nd
import core, source

BASE = "https://planetarycomputer.microsoft.com/api/"
ENV = {k: v for k, v in source.ENV.items() if k != "CPL_VSIL_CURL_ALLOWED_EXTENSIONS"}
METHOD, NEED, KEEP = 1, 4, 10              # 基準影像至少 4 景、最多取最近 10 景
_token = {"t": 0, "v": ""}


def token():
    if time.time() - _token["t"] > 1200:
        _token.update(v=source.get_json(BASE + "sas/v1/token/sentinel-1-rtc")["token"], t=time.time())
    return _token["v"]


def search(bbox, start, end, fetch=source.get_json):
    """{(臺灣日期, 軌道, 衛星): [item…]}。同一次通過的相鄰影像放在一起。"""
    url, out = BASE + "stac/v1/search?" + urllib.parse.urlencode({"collections": "sentinel-1-rtc", "bbox": ",".join(map(str, bbox)),
                                                                   "datetime": f"{start}T00:00:00Z/{end}T23:59:59Z", "limit": 200}), {}
    while url:
        page = fetch(url)
        for it in page["features"]:
            p = it["properties"]; day = (dt.datetime.fromisoformat(p["datetime"][:19]) + dt.timedelta(hours=8)).date().isoformat()
            if {"vv", "vh"} <= set(it["assets"]):
                out.setdefault((day, f"{p.get('sat:relative_orbit')}{p.get('sat:orbit_state', '?')[0]}", it["id"][:3]), []).append(it)
        url = next((l["href"] for l in page.get("links", []) if l["rel"] == "next" and l.get("method", "GET") == "GET"), None)
    return dict(sorted(out.items()))


def read_band(it, band, g):
    return source._warp(it["assets"][band]["href"] + "?" + token(), g, False, -32768, ENV)


def smooth_db(p, n=5):
    """5×5 平均壓低斑點雜訊，回傳 dB。"""
    ok = p > 0; w = nd.uniform_filter(ok.astype("float32"), n)
    m = nd.uniform_filter(np.where(ok, p, 0).astype("float32"), n) / np.maximum(w, 1e-6)
    return np.where(w > .4, 10 * np.log10(np.maximum(m, 1e-6)), np.nan).astype("float32")


def load(items, g, reader):
    out = []
    for band in ("vv", "vh"):
        a = None
        for it in items:
            b = reader(it, band, g); a = b if a is None else np.where(a > 0, a, b)
        out.append(smooth_db(a))
    return np.stack(out)


def dark(now, ref, th):
    d = ref - now
    with np.errstate(invalid="ignore"):
        return (now[1] <= th["vh_max"]) & (d[1] >= th["vh_drop"]) & (d.sum(0) >= th["sum_drop"])


def baselines(scenes, before, g, reader, saved):
    """每個（軌道, 衛星）和每條軌道的成湖前中位數影像。"""
    ref = dict(saved); groups = {}
    for (day, orb, sat), items in scenes.items():
        if day < before:
            groups.setdefault(f"{orb}_{sat}", []).append((day, items)); groups.setdefault(f"{orb}_*", []).append((day, items))
    cache = {}
    for k, rows in groups.items():
        if k in ref or len(rows) < NEED:
            continue
        stack = []
        for day, items in sorted(rows, key=lambda r: r[0])[-KEEP:]:
            c = (day, items[0]["id"])
            if c not in cache:
                try:
                    cache[c] = load(items, g, reader)
                except Exception as e:
                    print(f"  雷達基準 {day} 讀取失敗：{type(e).__name__}"); cache[c] = None
            if cache[c] is not None:
                stack.append(cache[c])
        if len(stack) >= NEED:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", RuntimeWarning); ref[k] = np.nanmedian(np.stack(stack), 0)
    return ref


def update(site, th, out, g, zone, foot, start, end, old, find=search, reader=read_band):
    """回傳逐景結果。foot 是光學影像確認過的湖面範圍；沒有時面積填 None，只記錄疑似範圍。"""
    folder = out / site["id"]; sf = out / "state" / "radar" / f"{site['id']}.npz"; born = site["period"][0]; saved = {}
    if sf.exists():
        z = np.load(sf)
        if int(z["method"]) == METHOD and str(z["born"]) == born and z["shape"].tolist() == [g["h"], g["w"]]:
            saved = {k: z[k].astype("float32") for k in z.files if "_" in k}
    if not saved:
        old = []
        for f in folder.glob("r*_*"):
            f.unlink()
        lead = dt.date.fromisoformat(born) - dt.timedelta(days=300)
        first = find(site["bbox"], min(start, lead).isoformat(), end.isoformat())
        ref = baselines(first, born, g, reader, {})
        if ref:
            sf.parent.mkdir(parents=True, exist_ok=True); np.savez_compressed(sf, method=METHOD, born=born, shape=[g["h"], g["w"]], **{k: v.astype("float16") for k, v in ref.items()})
        scenes = {k: v for k, v in first.items() if k[0] >= start.isoformat()}
    else:
        ref, scenes = saved, find(site["bbox"], start.isoformat(), end.isoformat())
    have, jobs = {r["key"]: r for r in old}, []
    for (day, orb, sat), items in scenes.items():
        key = f"r{day}_{orb}_{sat}"; base = ref.get(f"{orb}_{sat}", ref.get(f"{orb}_*"))
        if key not in have and base is not None:
            jobs.append((key, day, orb, sat, base, items))

    def fetch(job):
        try:
            return job, load(job[5], g, reader)
        except Exception as e:
            print(f"  雷達 {job[1]} 讀取失敗，下次重試：{type(e).__name__} {str(e)[:80]}"); return job, None
    if reader is read_band:
        token()
    with ThreadPoolExecutor(8) as pool:
        ready = pool.map(fetch, jobs) if jobs else []
        ready = list(ready)
    for (key, day, orb, sat, base, _), now in ready:
        if now is None:
            continue
        seen = ~np.isnan(now[1]) & ~np.isnan(base[1])
        if not zone.any() or seen[zone].mean() < .9:
            continue
        body, _, _ = core.lakes(dark(now, base, th) & zone, 50)
        Image.fromarray((body * 255).astype(np.uint8)).convert("1").save(folder / f"{key}_w.png", optimize=True)
        gray = np.clip((np.nan_to_num(now[1], nan=-28) + 28) / 20, 0, 1) * 255
        Image.fromarray(gray.astype(np.uint8)).resize(((g["w"] + 1) // 2, (g["h"] + 1) // 2), Image.BILINEAR).save(folder / f"{key}_vh.jpg", quality=60)
        have[key] = {"key": key, "date": day, "orbit": orb, "sat": sat}
    rows, near = [], nd.binary_dilation(foot, core.BOX, iterations=8) if foot.any() else None
    Image.fromarray(((near if near is not None else foot) * 255).astype(np.uint8)).convert("1").save(folder / "foot.png")
    first = (end - dt.timedelta(days=th["history_days"])).isoformat()
    for r in sorted(have.values(), key=lambda r: r["key"]):
        if r["date"] < first:
            for f in folder.glob(r["key"] + "_*"):
                f.unlink()
            continue
        w = np.array(Image.open(folder / f"{r['key']}_w.png")).astype(bool); _, lab, keep = core.lakes(w, 50)
        r["raw_m2"] = max((int((lab == k).sum()) for k in keep), default=0) * 100.0
        r["area_m2"] = None if near is None else float(core.lakes(w & near, 50)[0].sum()) * 100
        rows.append(r)
    return rows
