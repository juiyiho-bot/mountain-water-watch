# 山區水體觀測站

用免費的 Sentinel-2 衛星影像監測臺灣山區水體，架構延伸自 [南部布袋蓮觀測站](https://github.com/juiyiho-bot/hyacinth-watch)。網站是靜態頁面，由 GitHub Actions 每週一早上自動更新，不需要伺服器或資料帳號。

- **湖區追蹤**：已知堰塞湖，10 公尺解析度，回溯三年，每週一期湖面積。
- **全臺掃描**：山區谷底，20 公尺解析度，找出過去三年新出現的水體。

> 這是衛星判釋結果，不是警戒資訊。門檻尚未校正，發布數據前請先完成精度評估。

## 上線步驟

1. 把所有內容放到公開儲存庫的 `main` 分支（包含隱藏的 `.github` 資料夾）。
2. Settings → Pages，把 Source 設為 **GitHub Actions**。
3. Actions →「每週更新山區水體」→ Run workflow。

首次要回溯三年，全臺掃描一次跑不完時會先存檔，再執行一次就會接續。完成前網站顯示標明「模擬」的示範資料；之後要看示範，在網址後加 `?demo`。

## 判釋方法

1. 依 SCL 剔除雲與雲影。整張幾乎沒有雲時，「雲影」多半是山陰或深色水面被認錯，予以保留；反射率明顯是水卻被標成雲影的湖面也保留。
2. 用 Copernicus GLO-30 地形和拍攝當時的太陽角度計算投影陰影，陰影內當成沒有觀測。
3. MNDWI ≥ 0.15、NDVI ≤ −0.1、近紅外反射率 ≤ 0.22 為水體。近紅外上限用來排除雪；NDVI 上限用來排除雲縫薄霧和濕河床。
4. 只留山區谷底，並濾掉細窄溪流（追蹤用 `min_width_px`，預設 5 像元、50 公尺；掃描固定 3 像元、60 公尺）。
5. 掃描的「新水體」：連續兩次有效觀測都是水，且開始積水前一年內水面比例不到一成（至少四次觀測）。

## 雷達與水庫

- `pipeline/radar.py`：Sentinel-1 RTC（Microsoft Planetary Computer）。VH ≤ −16 dB、比成湖前暗 3 dB 以上、VV 與 VH 合計暗 6 dB 以上為水。只採計光學確認過的湖面範圍。
- `core.standing()`：用 JRC 全球地表水圖排除水庫、天然湖及其漲退帶。

## 設定（`pipeline/sites.json`）

| 設定 | 預設 | 意義 |
|---|---|---|
| `history_days` | 1100 | 回溯天數，約三年 |
| `lead_days` | 300 | 掃描另外往前讀的天數，用來建立「原本不是水」的基準 |
| `max_tile_cloud` | 80 | 整幅影像雲量上限（%） |
| `min_visible`／`solid_visible` | 0.2／0.4 | 谷底可見比例下限：採用影像／未見水體時仍視為可靠 |
| `min_lake_m2` | 3000 | 湖區追蹤的最小水面 |
| `alert_m2` | 10000 | 判斷漲退的最小變化（另需超過前三期中位數的三成） |
| `site_rel_m`／`scan_rel_m` | 200／90 | 只看比谷底高出多少公尺以內 |
| `scan_min_m2` | 10000 | 掃描的最小水體 |

每個湖區可用 `settings` 覆寫。`level` 是湖面高程，用來修正深谷的陰影。`exact: false` 的湖區只知道大致位置，首次更新後請依影像修正 `point`、`bbox` 和 `radius_m`。改了 `bbox` 會重抓該湖區。改了 `scan_` 開頭的設定、`relief_m` 或水體門檻，要把 `scan.py` 的 `METHOD` 加 1，才會用新設定重掃。

## 已知限制

- 光學影像看不穿雲，颱風豪雨後可能好幾週沒有影像。湖區追蹤已用雷達補空窗，全臺掃描仍只用光學。
- 地形資料測於 2011–2015 年，不含後來的崩塌與壩體。
- 深谷冬季長期在陰影內，湖面積會偏低或看不到。

## 本機執行

```
pip install -r pipeline/requirements.txt
python tests/test_all.py && python tests/parity.py
python pipeline/track.py --site mataian
python pipeline/scan.py --cell c1212_236
python -m http.server -d web 8000
```

## 資料來源

含修改後的 Copernicus Sentinel 資料（經 Element 84 Earth Search）；Copernicus DEM GLO-30（© DLR、Airbus，由歐盟與 ESA 提供）；底圖為內政部國土測繪中心臺灣通用電子地圖；海岸線為 Natural Earth。Sentinel-1 RTC 由 Microsoft Planetary Computer 提供；水庫範圍依據 EC JRC/Google Global Surface Water。堰塞湖位置與日期的來源列在 `pipeline/sites.json`。
