"""確認網頁（web/core.js）和 pipeline/core.py 算出的湖面積完全相同。需要 node。"""
import json, pathlib, subprocess, sys
import numpy as np
from PIL import Image
ROOT = pathlib.Path(__file__).parent.parent; sys.path.insert(0, str(ROOT / "pipeline"))
import core
d = ROOT / "web/demo-data"; cfg = json.loads((d / "index.json").read_text("utf-8"))["settings"]; zone = np.array(Image.open(d / "demo/zone.png")) > 127; n = 0
for f in sorted((d / "demo").glob("*_idx.png")):
    a = np.array(Image.open(f)); m, v, r, ok = core.decode(a); py = int(core.lakes(core.water(m, v, r, cfg) & ok & zone, 30, 5)[0].sum())
    rgba = np.dstack([a, np.full(a.shape[:2], 255, np.uint8)]).tobytes()
    js = subprocess.run(["node", "-e", """require(process.argv[1]);const b=require('fs').readFileSync(0),[w,h]=[+process.argv[2],+process.argv[3]],n=w*h*4,M=globalThis.MW;
let s=0;for(const v of M.lakes(M.classify(b.subarray(0,n),JSON.parse(process.argv[4])),b.subarray(n),w,h,30,5))s+=v;console.log(s)""", str(ROOT / "web/core.js"), str(a.shape[1]), str(a.shape[0]), json.dumps(cfg)], input=rgba + zone.astype(np.uint8).tobytes(), capture_output=True, check=True)
    assert int(js.stdout) == py, (f.name, int(js.stdout), py); n += 1
print(f"ok {n} 期影像一致")
