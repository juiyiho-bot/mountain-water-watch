"""模擬的山谷：彎曲河谷、兩側陡坡、會長大和消失的堰塞湖、雲、投影陰影、冬季高山積雪。
測試和介面示範共用。所有數值都是編造的，不代表任何實際地點。"""
import datetime as dt, math, pathlib, sys
import numpy as np
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / "pipeline"))
import core

CENTER = (121.2, 23.5)
LAKE = [("2025-06-01", 0), ("2025-07-18", 0), ("2025-07-26", 62), ("2025-08-20", 118), ("2025-09-20", 150), ("2025-09-25", 40), ("2025-12-20", 26), ("2026-03-01", 0), ("2026-12-31", 0)]


def noise(x, y, scale, seed):
    r = np.random.default_rng(seed); out = 0
    for _ in range(9):
        a, p = r.uniform(0, 2 * math.pi), r.uniform(0, 2 * math.pi)
        out = out + np.sin((x * math.cos(a) + y * math.sin(a)) / scale * r.uniform(.6, 1.6) + p)
    return out / 9


def local(g):
    """格網每個像元相對中心的東、北距離（公尺）。"""
    cx, cy = core.merc(*CENTER); k = math.cos(math.radians(CENTER[1]))
    x = (g["x0"] + (np.arange(g["w"]) + .5) * g["res"] - cx) * k
    y = (g["y0"] - (np.arange(g["h"]) + .5) * g["res"] - cy) * k
    return np.meshgrid(x, y)


def axis(x):
    return 420 * np.sin(x / 900) + 160 * np.sin(x / 370 + 1)


def height(x, y):
    off = np.abs(y - axis(x)) * .86
    wall = 1150 * (1 - np.exp(-np.maximum(off - 45, 0) / 900)) + 170 * noise(x, y, 260, 3) * np.clip(off / 500, 0, 1)
    return (900 - x * .045 + np.maximum(wall, 0) + 14 * noise(x, y, 60, 5) * np.clip(off / 200, 0, 1)).astype("float32")


def depth(d):
    t = dt.date.fromisoformat(d).toordinal(); k = [(dt.date.fromisoformat(a).toordinal(), v) for a, v in LAKE]
    return float(np.interp(t, *zip(*k)))


def lake(x, y, d):
    """壩在 x=300，上游在西側（x 較小、地勢較高）。"""
    v = depth(d); dam = 900 - 300 * .045
    return (x < 300) & (x > -2600) & (height(x, y) < dam + v) & (np.abs(y - axis(x)) < 700) if v > 0 else np.zeros(x.shape, bool)


SPEC = {"blue": (.055, .035, .11), "green": (.09, .065, .14), "red": (.085, .04, .16), "nir": (.05, .3, .2), "swir16": (.012, .14, .24)}   # 濁水、森林、裸地
SNOW = {"blue": .8, "green": .78, "red": .75, "nir": .7, "swir16": .08}


def sun_of(d):
    n = dt.date.fromisoformat(d).timetuple().tm_yday; s = math.cos(2 * math.pi * (n - 172) / 365)
    return round(130 - 25 * s, 1), round(56 + 18 * s, 1)


def clouds(x, y, d, amount):
    if amount <= 0:
        return np.zeros(x.shape, bool)
    s = dt.date.fromisoformat(d).toordinal(); f = noise(x, y, 900, s) + .35 * noise(x, y, 260, s + 1)
    return f > np.quantile(f, max(0, 1 - amount))


class World:
    def __init__(self, days):
        self.days = days                     # {日期: 雲量比例}

    def find(self, bbox, start, end, _max):
        out = {}
        for d in self.days:
            if start <= d <= end:
                az, el = sun_of(d)
                out[d] = [{"id": f"SIM-{d}", "properties": {"view:sun_azimuth": az, "view:sun_elevation": el},
                           "assets": {b: (d, b) for b in (*SPEC, "scl")}}]
        return dict(sorted(out.items()))

    def dem(self, g):
        return height(*local(g))

    def read(self, asset, g, categorical=False):
        d, b = asset; x, y = local(g); full = np.ones(x.shape, bool); cl = clouds(x, y, d, self.days[d])
        if categorical:
            return np.where(cl, 9, 5).astype("uint8"), full
        h = height(x, y); wet, forest, bare = SPEC[b]
        slide = (np.abs(x - 420) < 420) & (y > axis(x) - 60) & (y < axis(x) + 1100 - 1.4 * np.abs(x - 420)) & (d >= "2025-07-20")
        off = np.abs(y - axis(x)) * .86; tone = 1 + .16 * noise(x, y, 45, 11) + .1 * noise(x, y, 25, 12)
        v = np.where(slide | (off < 60), bare, forest) * tone
        v = np.where(off < 7, wet * .5 + v * .5, v)
        v = np.where(lake(x, y, d), wet * (1 + .04 * noise(x, y, 200, 13)), v)
        if d[5:7] in ("01", "02"):
            v = np.where(h > 1950, SNOW[b], v)
        n = core.pad(g, int(2500 / g["px_m"])); k = (n["w"] - g["w"]) // 2; hh = height(*local(n))
        sh = core.cast_shade(hh, g["px_m"], *sun_of(d))[k:-k, k:-k]
        az, el = (math.radians(q) for q in sun_of(d)); gy, gx = np.gradient(h, g["px_m"])
        light = np.clip((math.sin(el) - math.cos(el) * (gx * math.sin(az) - gy * math.cos(az))) / np.sqrt(1 + gx ** 2 + gy ** 2) / math.sin(el), .35, 1.35)
        v = np.where(lake(x, y, d), v, v * light)
        v = np.where(sh, {"blue": .03, "green": .018, "red": .01, "nir": .02, "swir16": .004}[b], v)
        return np.where(cl, .55 + .1 * noise(x, y, 150, 14), v).astype("float32"), full
