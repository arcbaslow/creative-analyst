# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "scipy"]
# ///
import csv
import json
import math
import statistics
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
from scipy.stats import spearmanr

MIN_N = 100
MIN_RHO = 0.2
PREDICTORS = ("covered", "top", "bottom")


def log_ctr_ratio(a: dict) -> float:
    return math.log((a["vc"] + 0.5) / (a["vi"] + 1)) - math.log((a["fc"] + 0.5) / (a["fi"] + 1))


def centred(rows: list, key: str) -> list:
    by_account = defaultdict(list)
    for r in rows:
        by_account[r["account"]].append(r[key])
    med = {a: statistics.median(v) for a, v in by_account.items()}
    return [r[key] - med[r["account"]] for r in rows]


def rho(rows: list, pred: str, within: bool) -> float:
    if within:
        x, y = centred(rows, pred), centred(rows, "y")
    else:
        x, y = [r[pred] for r in rows], [r["y"] for r in rows]
    return float(spearmanr(x, y).statistic)


def cluster_ci(rows: list, pred: str, within: bool, rounds: int = 2000) -> tuple[float, float]:
    # Images in one account share audience and template, so whole accounts are resampled.
    by_account = defaultdict(list)
    for r in rows:
        by_account[r["account"]].append(r)
    accounts = list(by_account)
    rng = np.random.default_rng(0)
    rhos = []
    for _ in range(rounds):
        sample = []
        for i, a in enumerate(rng.choice(len(accounts), len(accounts))):
            sample += [dict(r, account=f"{accounts[a]}#{i}") for r in by_account[accounts[a]]]
        rhos.append(rho(sample, pred, within))
    lo, hi = np.nanpercentile(rhos, [2.5, 97.5])
    return float(lo), float(hi)


def main() -> None:
    if len(sys.argv) not in (3, 4):
        sys.exit("usage: validate.py <ads.csv> <attention.json> [min impressions per side, default 3000]")
    min_impr = int(sys.argv[3]) if len(sys.argv) == 4 else 3000
    att = {Path(r["image"]).resolve(): r for r in json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))}

    # Ads that share an image are not independent observations, so counts are pooled per image.
    images = defaultdict(lambda: {"fi": 0, "fc": 0, "vi": 0, "vc": 0, "accounts": set()})
    with open(sys.argv[1], encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            path = Path(row["image_path"]).resolve()
            if "attention_share_916" not in att.get(path, {}):
                continue
            a = images[path]
            a["accounts"].add(row["account"])
            for key, col in (("fi", "feed_impr"), ("fc", "feed_clicks"), ("vi", "vert_impr"), ("vc", "vert_clicks")):
                a[key] += int(row[col] or 0)

    rows = []
    for path, a in images.items():
        if a["fi"] < min_impr or a["vi"] < min_impr or len(a["accounts"]) != 1:
            continue
        share, prior = att[path]["attention_share_916"], att[path]["prior_share_916"]
        rows.append({
            "account": next(iter(a["accounts"])),
            "y": log_ctr_ratio(a),
            "covered": (1 - share["safe"]) - (1 - prior["safe"]),
            "top": share["top"] - prior["top"],
            "bottom": share["bottom"] - prior["bottom"],
        })

    counts = defaultdict(int)
    for r in rows:
        counts[r["account"]] += 1
    within_rows = [r for r in rows if counts[r["account"]] >= 3]
    results = {"min_impressions_per_side": min_impr, "images": len(rows), "accounts": len(counts),
               "within_images": len(within_rows), "within_accounts": sum(1 for c in counts.values() if c >= 3),
               "tests": []}
    for within, sub in ((False, rows), (True, within_rows)):
        if len(sub) < 10:
            continue
        for pred in PREDICTORS:
            lo, hi = cluster_ci(sub, pred, within)
            results["tests"].append({"within_account": within, "predictor": pred, "n": len(sub),
                                     "rho": round(rho(sub, pred, within), 3), "ci95": [round(lo, 3), round(hi, 3)]})

    main_test = next((t for t in results["tests"] if t["within_account"] and t["predictor"] == "covered"), None)
    if main_test is None or main_test["n"] < MIN_N:
        verdict = f"insufficient: need {MIN_N}+ images in accounts with 3+ images"
    elif main_test["rho"] <= -MIN_RHO and main_test["ci95"][1] < 0:
        verdict = "pass: more predicted attention under the vertical UI goes with lower vertical CTR"
    else:
        verdict = "fail: keep the attention layer illustrative"
    results["verdict"] = verdict
    print(json.dumps(results, indent=1))


if __name__ == "__main__":
    main()
