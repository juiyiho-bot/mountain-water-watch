"""衛星影像與地形資料的讀取。全部免帳號。"""
import json, math, time, urllib.error, urllib.parse, urllib.request
import numpy as np

API = "https://earth-search.aws.element84.com/v1/search"
COLLECTIONS = ("sentinel-2-c1-l2a", "sentinel-2-l2a")   # 前者缺的日期才用後者
DEM = "https://copernicus-dem-30m.s3.amazonaws.com/{0}/{0}.tif"
ENV = dict(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_HTTP_MAX_RETRY=4, GDAL_HTTP_RETRY_DELAY=2,
           CPL_VSIL_CURL_ALLOWED_EXTENSIONS=".tif", GDAL_HTTP_MULTIPLEX="YES")


def get_json(url, tries=4):
    for i in range(tries):
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                return json.load(r)
        except Exception:
            if i == tries - 1:
                raise
            time.sleep(3 * 2 ** i)


def search(bbox, start, end, max_cloud, fetch=get_json):
    """{日期: [STAC item…]}。同日相鄰圖幅放在一起，稍後鑲嵌。
    舊集合的反射率位移已經扣除，中繼資料卻仍寫 -0.1，照抄會重複扣除，所以改成 0。"""
    out = {}
    for c in COLLECTIONS:
        q = {"collections": c, "bbox": ",".join(map(str, bbox)), "limit": 100,
             "datetime": f"{start}T00:00:00Z/{end}T23:59:59Z"}
        url, days = API + "?" + urllib.parse.urlencode(q), {}
        while url:
            page = fetch(url)
            for it in page["features"]:
                p = it["properties"]
                if p.get("eo:cloud_cover", 100) > max_cloud:
                    continue
                if c == "sentinel-2-l2a":
                    if not p.get("earthsearch:boa_offset_applied") and float(p.get("s2:processing_baseline", "99")) >= 4:
                        continue
                    for a in it["assets"].values():
                        for b in a.get("raster:bands", []):
                            b["offset"] = 0
                days.setdefault(p["datetime"][:10], []).append(it)
            url = next((l["href"] for l in page.get("links", []) if l["rel"] == "next" and l.get("method", "GET") == "GET"), None)
        for d, items in days.items():
            out.setdefault(d, items)
    return dict(sorted(out.items()))


def _warp(href, g, categorical, nodata=0, env=ENV):
    import rasterio
    from rasterio.enums import Resampling
    from rasterio.transform import from_origin
    from rasterio.vrt import WarpedVRT
    with rasterio.Env(**env), rasterio.open(href) as src:
        with WarpedVRT(src, crs="EPSG:3857", src_nodata=nodata, nodata=nodata,
                       transform=from_origin(g["x0"], g["y0"], g["res"], g["res"]), width=g["w"], height=g["h"],
                       resampling=Resampling.nearest if categorical else Resampling.bilinear) as v:
            return v.read(1)


def read_asset(asset, g, categorical=False):
    dn = _warp(asset["href"], g, categorical)
    if categorical:
        return dn, dn > 0
    rb = (asset.get("raster:bands") or [{}])[0]
    return dn.astype("float32") * rb.get("scale", 1e-4) + rb.get("offset", 0.0), dn > 0


def mosaic(items, name, g, reader, categorical=False):
    out = ok = None
    for it in items:
        a, m = reader(it["assets"][name], g, categorical)
        if out is None:
            out, ok = a.copy(), m.copy()
        else:
            fill = m & ~ok
            out[fill] = a[fill]; ok |= m
        if ok.all():
            break
    return out, ok


def sun(items):
    """(方位角, 高度角)；中繼資料沒有時回傳 None。"""
    for it in items:
        p = it["properties"]
        if p.get("view:sun_azimuth") is not None and p.get("view:sun_elevation") is not None:
            return float(p["view:sun_azimuth"]), float(p["view:sun_elevation"])
    return None


def read_dem(g):
    """Copernicus GLO-30。海上沒有圖幅的地方填 0。注意這是 2011–2015 年的地形，不含後來的崩塌與壩體。"""
    from rasterio.errors import RasterioIOError
    import core
    w, n = core.to_ll(g["x0"], g["y0"]); e, s = core.to_ll(g["x0"] + g["w"] * g["res"], g["y0"] - g["h"] * g["res"])
    out = np.zeros((g["h"], g["w"]), "float32"); got = 0
    for la in range(math.floor(s), math.floor(n) + 1):
        for lo in range(math.floor(w), math.floor(e) + 1):
            name = f"Copernicus_DSM_COG_10_N{la:02d}_00_E{lo:03d}_00_DEM"
            try:
                a = _warp(DEM.format(name), g, False, -9999)
            except RasterioIOError as err:
                if not missing(DEM.format(name)):          # 連線失敗不能當成海面
                    raise
                continue
            out = np.where(a > -9000, a, out); got += 1
    if not got:
        raise RuntimeError("找不到地形資料")
    return out


# 歐盟 JRC 全球地表水圖：1984–2021 年各像元的水面出現頻率（%）
OCCURRENCE = "https://storage.googleapis.com/global-surface-water/downloads2021/occurrence/occurrence_120E_30Nv1_4_2021.tif"


def read_occurrence(g):
    a = _warp(OCCURRENCE, g, True, 255)
    return np.where(a > 100, 0, a)


def missing(url):
    try:
        urllib.request.urlopen(urllib.request.Request(url, method="HEAD"), timeout=60).close()
        return False
    except urllib.error.HTTPError as e:
        return e.code == 404
    except Exception:
        return False
