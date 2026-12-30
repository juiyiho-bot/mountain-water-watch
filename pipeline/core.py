"""指標、編碼、地形陰影、水體判釋。編碼與 water() 的規則和 web/core.js 相同，修改時兩邊要一起改。"""
import math
import numpy as np
from scipy import ndimage as nd

R = 6378137.0
# 指標影像（PNG）：紅=MNDWI、綠=NDVI、藍=近紅外反射率，數值 1–255。
# 紅=0 代表沒有觀測，此時綠色通道記錄原因：0 影像未涵蓋、1 雲、2 地形陰影
RANGES = {"mndwi": (-1.0, 1.0), "ndvi": (-1.0, 1.0), "nir": (0.0, 0.5)}
NODATA, CLOUD, SHADE = 0, 1, 2
BOX = np.ones((3, 3), bool)


def merc(lon, lat):
    return R * math.radians(lon), R * math.log(math.tan(math.pi / 4 + math.radians(lat) / 2))


def to_ll(x, y):
    return math.degrees(x / R), math.degrees(2 * math.atan(math.exp(y / R)) - math.pi / 2)


def grid_for(bbox, ground=10.0):
    w, s, e, n = bbox
    res = ground / math.cos(math.radians((s + n) / 2))
    x0, y0 = merc(w, n)
    x1, y1 = merc(e, s)
    return {"x0": x0, "y0": y0, "res": res, "w": math.ceil((x1 - x0) / res),
            "h": math.ceil((y0 - y1) / res), "px_m": ground}


def pad(g, n):
    return {**g, "x0": g["x0"] - n * g["res"], "y0": g["y0"] + n * g["res"], "w": g["w"] + 2 * n, "h": g["h"] + 2 * n}


def px_ll(g, col, row):
    return to_ll(g["x0"] + (col + .5) * g["res"], g["y0"] - (row + .5) * g["res"])


def ll_px(g, lon, lat):
    x, y = merc(lon, lat)
    return (x - g["x0"]) / g["res"] - .5, (g["y0"] - y) / g["res"] - .5


def _nd(a, b):
    s = a + b
    return np.where(np.abs(s) > 1e-6, (a - b) / np.where(np.abs(s) > 1e-6, s, 1), 0)


def indices(green, red, nir, swir):
    green, red, nir, swir = (np.clip(b, 0.0001, 1.5) for b in (green, red, nir, swir))
    return _nd(green, swir), _nd(nir, red), nir


# ---- 雲 ----
def clouded(scl, seen):
    """SCL：1 飽和 3 雲影 8/9 雲 10 卷雲 11 雪。
    幾乎沒有雲時，「雲影」多半是把深色水面或山陰認錯，不當成雲。"""
    bad = [1, 8, 9, 10, 11]
    if seen.any() and np.isin(scl[seen], (8, 9, 10)).mean() > .005:
        bad.append(3)
    return np.isin(scl, bad)


def standing(occ, px):
    """長年存在的大片水域（水庫、天然湖）與其漲退帶。occ 是水面出現頻率（%）。
    核心：頻率六成以上、寬度達 100 公尺、面積達 5 公頃；往外延伸到頻率 5% 以上的相連水面，再留 60 公尺緩衝。"""
    n = max(1, int(50 / px)); disk = np.ones((2 * n + 1, 2 * n + 1), bool)
    core = nd.binary_opening(occ >= 60, disk); lab, k = nd.label(core, BOX)
    if not k:
        return np.zeros(occ.shape, bool)
    size = np.bincount(lab.ravel()); big = np.isin(lab, [i for i in range(1, k + 1) if size[i] * px * px >= 5e4])
    if not big.any():
        return big
    return nd.binary_dilation(nd.binary_dilation(big, BOX, iterations=int(1500 / px), mask=(occ >= 5) | big), BOX, iterations=max(1, int(60 / px)))


def plain_water(mndwi, ndvi, nir, green):
    """雲分類常把堰塞湖的深色水面當成雲影。光譜上明顯是水的像元不當成雲。
    真正的雲影綠光反射率約 0.02，湖面約 0.06 以上（2025 年馬太鞍溪影像實測）。"""
    return (mndwi >= .35) & (ndvi <= -.1) & (nir <= .15) & (green >= .025)


# ---- 地形 ----
def cast_shade(dem, px, az, el):
    """依太陽方位角、高度角（度）計算地形投影陰影。山谷深色陰影的光譜和水很像，一定要先剔除。"""
    H, W = dem.shape
    out = np.zeros((H, W), bool)
    t = math.tan(math.radians(max(el, 5)))
    dx, dy = math.sin(math.radians(az)), -math.cos(math.radians(az))
    far = int((float(dem.max()) - float(dem.min())) / t / px) + 1
    k = 1.0
    while k <= far:
        ox, oy = round(dx * k), round(dy * k)
        if abs(ox) >= W or abs(oy) >= H:
            break
        d = math.hypot(ox, oy) * px
        ys, xs = slice(max(0, -oy), min(H, H - oy)), slice(max(0, -ox), min(W, W - ox))
        yt, xt = slice(max(0, oy), min(H, H + oy)), slice(max(0, ox), min(W, W + ox))
        if d:
            out[ys, xs] |= dem[yt, xt] - dem[ys, xs] > d * t
        k += 1 if k < 60 else 2
    return nd.binary_dilation(out, BOX)


def valley(dem, px, max_rel, relief=150.0):
    """山區谷底：比 500 公尺內最低點高出不超過 max_rel，而且 1.5 公里內高差達 relief。"""
    f = lambda m: 2 * int(m / px) + 1
    low = nd.minimum_filter(dem, f(500))
    tall = nd.maximum_filter(dem, f(1500)) - nd.minimum_filter(dem, f(1500))
    return (dem - low <= max_rel) & (tall >= relief)


# ---- 編碼 ----
def encode(mndwi, ndvi, nir, cloud, shade, seen):
    out = np.zeros(mndwi.shape + (3,), np.uint8)
    for i, (k, a) in enumerate(zip(RANGES, (mndwi, ndvi, nir))):
        lo, hi = RANGES[k]
        out[..., i] = np.floor(np.clip((a - lo) / (hi - lo), 0, 1) * 254 + .5) + 1
    for m, why in ((shade, SHADE), (cloud, CLOUD), (~seen, NODATA)):
        out[m] = (0, why, 0)
    return out


def decode(img):
    v = [(img[..., i].astype(np.float32) - 1) / 254 * (hi - lo) + lo for i, (lo, hi) in enumerate(RANGES.values())]
    return (*v, img[..., 0] > 0)


def water(mndwi, ndvi, nir, th):
    """近紅外上限用來排除雪和亮雲；含砂濃的堰塞湖近紅外偏高，不能設太低。"""
    return (mndwi >= th["mndwi_min"]) & (ndvi <= th["ndvi_max"]) & (nir <= th["nir_max"])


def lakes(mask, min_px, wide=3):
    """只留有一定寬度的水面：至少容得下 wide×wide 像元（3 或 5），濾掉細窄溪流與零星雜點。"""
    core = nd.binary_erosion(mask, BOX)
    body = nd.binary_dilation(core, BOX, iterations=2, mask=mask)
    lab, n = nd.label(body, BOX)
    if not n:
        return np.zeros(mask.shape, bool), lab, []
    size = np.bincount(lab.ravel())
    roomy = set(np.unique(lab[nd.binary_erosion(core, BOX)])) if wide == 5 else range(1, n + 1)
    keep = [k for k in range(1, n + 1) if size[k] >= min_px and k in roomy]
    return np.isin(lab, keep), lab, keep


def shift(img, ref):
    """相位相關：img 相對 ref 往東、往北偏了幾個像元，以及峰值銳利程度。"""
    a = np.where(np.isnan(img), 0, img - np.nanmean(img)); b = ref - ref.mean()
    x = np.fft.rfft2(a) * np.conj(np.fft.rfft2(b))
    c = np.fft.irfft2(x / np.maximum(np.abs(x), 1e-6), s=ref.shape)
    h, w = ref.shape; dy, dx = np.unravel_index(np.argmax(c), c.shape)
    return (int(dx) + w // 2) % w - w // 2, -((int(dy) + h // 2) % h - h // 2), float(c.max() / max(c.std(), 1e-12))
