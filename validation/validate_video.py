# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "scipy"]
# ///
import csv
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

from validate import MIN_N, MIN_RHO, cluster_ci, rho

PREDICTORS = ("entropy", "covered")


def main() -> None:
    if len(sys.argv) not in (3, 4):
        sys.exit("usage: validate_video.py <videos.csv> <attention.json> [min vertical impressions, default 3000]")
    min_impr = int(sys.argv[3]) if len(sys.argv) == 4 else 3000

    # Frames are named <video_id>_f<k>; a video's predictors are the means over its hook frames.
    frames = defaultdict(list)
    for r in json.loads(Path(sys.argv[2]).read_text(encoding="utf-8")):
        if "attention_share_916" in r:
            frames[Path(r["image"]).stem.rsplit("_f", 1)[0]].append(r)

    videos = defaultdict(lambda: {"vi": 0, "v2": 0, "accounts": set()})
    with open(sys.argv[1], encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            if row["video_id"] in frames:
                v = videos[row["video_id"]]
                v["accounts"].add(row["account"])
                v["vi"] += int(row["vert_impr"] or 0)
                v["v2"] += int(row["vert_2s"] or 0)

    rows = []
    for vid, v in videos.items():
        if v["vi"] < min_impr or len(v["accounts"]) != 1:
            continue
        fr = frames[vid]
        rows.append({
            "account": next(iter(v["accounts"])),
            "y": math.log((v["v2"] + 0.5) / (v["vi"] - v["v2"] + 0.5)),
            "entropy": sum(r["entropy"] for r in fr) / len(fr),
            "covered": sum((1 - r["attention_share_916"]["safe"]) - (1 - r["prior_share_916"]["safe"]) for r in fr) / len(fr),
        })

    counts = defaultdict(int)
    for r in rows:
        counts[r["account"]] += 1
    within_rows = [r for r in rows if counts[r["account"]] >= 3]
    results = {"min_vertical_impressions": min_impr, "videos": len(rows), "accounts": len(counts),
               "within_videos": len(within_rows), "within_accounts": sum(1 for c in counts.values() if c >= 3),
               "tests": []}
    for within, sub in ((False, rows), (True, within_rows)):
        if len(sub) < 10:
            continue
        for pred in PREDICTORS:
            lo, hi = cluster_ci(sub, pred, within)
            results["tests"].append({"within_account": within, "predictor": pred, "n": len(sub),
                                     "rho": round(rho(sub, pred, within), 3), "ci95": [round(lo, 3), round(hi, 3)]})

    main_test = next((t for t in results["tests"] if t["within_account"] and t["predictor"] == "entropy"), None)
    if main_test is None or main_test["n"] < MIN_N:
        verdict = f"insufficient: need {MIN_N}+ videos in accounts with 3+ videos"
    elif main_test["rho"] <= -MIN_RHO and main_test["ci95"][1] < 0:
        verdict = "pass: more focused predicted attention in the first 1.5 s goes with a higher 2-second play rate"
    else:
        verdict = "fail: keep the attention layer illustrative for video"
    results["verdict"] = verdict
    print(json.dumps(results, indent=1))


if __name__ == "__main__":
    main()
