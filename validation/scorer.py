# /// script
# requires-python = ">=3.10"
# dependencies = [
#   "torch", "torchvision", "numpy", "scipy", "scikit-learn", "pillow", "ftfy", "regex", "tqdm",
#   "clip @ git+https://github.com/openai/CLIP.git@d05afc436d78f1c48dc0dbf8e5980a9d471f35f6",
# ]
# ///
import csv
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
from scipy.stats import spearmanr
from sklearn.decomposition import PCA
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler

TOP, BOTTOM = 0.14, 0.35
KINDS = ("text", "cta", "offer", "face", "legal")


def embed(paths: list[Path], cache: Path) -> dict:
    have = dict(np.load(cache)) if cache.exists() else {}
    todo = [p for p in paths if str(p) not in have]
    if todo:
        import clip
        import torch
        from PIL import Image
        model, prep = clip.load("RN50x64", device="cpu")
        with torch.no_grad():
            for p in todo:
                v = model.encode_image(prep(Image.open(p).convert("RGB")).unsqueeze(0))[0].numpy()
                have[str(p)] = v / np.linalg.norm(v)
        np.savez(cache, **have)
    return {p: have[str(p)] for p in paths}


def box_features(el: dict, amap: np.ndarray) -> dict:
    w, h = el["size"]
    my, mx = amap.shape
    f = {}
    for kind in KINDS:
        boxes = [e["box"] for e in el["elements"] if e["kind"] == kind]
        area = mass = 0.0
        covered = 0.0
        for x0, y0, x1, y1 in boxes:
            area += (x1 - x0) * (y1 - y0) / (w * h)
            mass += float(amap[int(y0 / h * my):max(int(y1 / h * my), int(y0 / h * my) + 1),
                               int(x0 / w * mx):max(int(x1 / w * mx), int(x0 / w * mx) + 1)].sum())
            cy = (y0 + y1) / 2 / h
            covered = max(covered, float(cy < TOP or cy > 1 - BOTTOM))
        f[f"{kind}_area"], f[f"{kind}_attention"], f[f"{kind}_covered"] = area, mass, covered
    return f


def loao(rows: list, cols: list, target: str, pca: int = 0) -> dict:
    accounts = sorted({r["account"] for r in rows})
    pred = np.zeros(len(rows))
    for held in accounts:
        tr = [i for i, r in enumerate(rows) if r["account"] != held]
        te = [i for i, r in enumerate(rows) if r["account"] == held]
        X = np.array([[rows[i][c] for c in cols] if not pca else rows[i]["emb"] for i in range(len(rows))])
        if pca:
            p = PCA(n_components=pca, svd_solver="full").fit(X[tr])
            X = p.transform(X)
        sc = StandardScaler().fit(X[tr])
        m = Ridge(alpha=10.0).fit(sc.transform(X[tr]), [rows[i][target] for i in tr])
        out = m.predict(sc.transform(X[te]))
        pred[te] = out - np.median(out)
    y = np.array([r[target] for r in rows])
    r2 = 1 - ((y - pred) ** 2).sum() / (y ** 2).sum()
    rho = float(spearmanr(pred, y).statistic)
    rng = np.random.default_rng(0)
    idx = {a: [i for i, r in enumerate(rows) if r["account"] == a] for a in accounts}
    boots = []
    for _ in range(2000):
        s = [i for a in rng.choice(accounts, len(accounts)) for i in idx[a]]
        boots.append(spearmanr(pred[s], y[s]).statistic)
    lo, hi = np.nanpercentile(boots, [2.5, 97.5])
    return {"r2_oos": round(float(r2), 3), "rho": round(rho, 3), "ci95": [round(float(lo), 3), round(float(hi), 3)]}


def main() -> None:
    if len(sys.argv) not in (4, 5):
        sys.exit("usage: scorer.py <ads.csv> <attention.json> <elements.json> [min impressions per side, default 3000]")
    min_impr = int(sys.argv[4]) if len(sys.argv) == 5 else 3000
    att = {Path(r["image"]).resolve(): r for r in json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))}
    els = {Path(r["image"]).resolve(): r for r in json.loads(Path(sys.argv[3]).read_text(encoding="utf-8"))}

    images = defaultdict(lambda: {"fi": 0, "fc": 0, "vi": 0, "vc": 0, "accounts": set()})
    with open(sys.argv[1], encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            p = Path(row["image_path"]).resolve()
            if "attention_share_916" not in att.get(p, {}) or p not in els:
                continue
            a = images[p]
            a["accounts"].add(row["account"])
            for key, col in (("fi", "feed_impr"), ("fc", "feed_clicks"), ("vi", "vert_impr"), ("vc", "vert_clicks")):
                a[key] += int(row[col] or 0)
    keep = [p for p, a in images.items() if a["fi"] >= min_impr and a["vi"] >= min_impr and len(a["accounts"]) == 1]
    counts = defaultdict(int)
    for p in keep:
        counts[next(iter(images[p]["accounts"]))] += 1
    keep = [p for p in keep if counts[next(iter(images[p]["accounts"]))] >= 3]
    emb = embed(keep, Path(sys.argv[2]).with_name("clip_embeddings.npz"))

    rows = []
    for p in keep:
        a, r = images[p], att[p]
        share, prior = r["attention_share_916"], r["prior_share_916"]
        row = {"account": next(iter(a["accounts"])), "emb": emb[p],
               "y_vert": math.log((a["vc"] + 0.5) / (a["vi"] + 1)),
               "y_ratio": math.log((a["vc"] + 0.5) / (a["vi"] + 1)) - math.log((a["fc"] + 0.5) / (a["fi"] + 1)),
               "covered": (1 - share["safe"]) - (1 - prior["safe"]), "top": share["top"] - prior["top"],
               "bottom": share["bottom"] - prior["bottom"], "entropy": r["entropy"]}
        row.update(box_features(els[p], np.load(r["map"])))
        rows.append(row)

    # Accounts differ in audience and objective, so every target and feature is taken relative to its account median.
    for acc in counts:
        members = [r for r in rows if r["account"] == acc]
        if members:
            centre = np.median([r["emb"] for r in members], axis=0)
            for r in members:
                r["emb"] = r["emb"] - centre
    numeric = [k for k in rows[0] if k not in ("account", "emb")]
    for k in numeric:
        for acc in counts:
            vals = [r[k] for r in rows if r["account"] == acc]
            if vals:
                med = float(np.median(vals))
                for r in rows:
                    if r["account"] == acc:
                        r[k] -= med

    sets = {
        "attention zones": ["covered", "top", "bottom", "entropy"],
        "elements": [f"{k}_{s}" for k in KINDS for s in ("area", "covered")],
        "elements + attention on them": [f"{k}_{s}" for k in KINDS for s in ("area", "covered", "attention")] + ["entropy"],
    }
    results = {"min_impressions_per_side": min_impr, "images": len(rows), "accounts": len({r["account"] for r in rows}),
               "baseline": "account median (r2_oos 0 by construction)", "models": []}
    for target in ("y_vert", "y_ratio"):
        for name, cols in sets.items():
            results["models"].append({"target": target, "features": name, **loao(rows, cols, target)})
        results["models"].append({"target": target, "features": "CLIP embedding, 10 PCA components", **loao(rows, [], target, pca=10)})
    print(json.dumps(results, indent=1))


if __name__ == "__main__":
    main()
