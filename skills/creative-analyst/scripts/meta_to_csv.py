# /// script
# requires-python = ">=3.10"
# ///
import argparse
import csv
import json
from pathlib import Path

COLUMNS = ["account", "market", "campaign", "goal", "ad_id", "ad_name", "image_hash", "video_id",
           "currency", "spend", "results", "imp_h1", "clk_h1", "imp_h2", "clk_h2", "frequency"]


def load(path: str, key: str) -> list:
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    v = d.get(key, [])
    return json.loads(v) if isinstance(v, str) else v


MIN_IMP = 2000


def num(v) -> float:
    if isinstance(v, dict):
        v = v.get("value")
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def main() -> None:
    ap = argparse.ArgumentParser(description="Turn saved Meta Ads MCP outputs into meta.csv for portfolio.py.")
    ap.add_argument("--h1", nargs="+", required=True, help="ads_get_ad_entities outputs (level=ad) for the first half")
    ap.add_argument("--h2", nargs="+", required=True, help="the same query for the second half")
    ap.add_argument("--creatives", nargs="*", default=[], help="ads_get_creatives outputs with image_hash, video_id, asset_feed_spec")
    ap.add_argument("--market", nargs="*", default=[], help="account=market pairs, e.g. 123=KZ")
    ap.add_argument("--out", default="meta.csv")
    a = ap.parse_args()

    markets = {k.removeprefix("act_"): v for k, v in (m.split("=", 1) for m in a.market)}
    creatives = {c["id"]: c for f in a.creatives for c in load(f, "ad_creatives")}
    ads = {}
    for half, files in (("h1", a.h1), ("h2", a.h2)):
        for f in files:
            for e in load(f, "ad_entities"):
                ad = ads.setdefault(e["id"], {k: "" for k in COLUMNS} | {
                    "account": e.get("account_id", ""), "campaign": e.get("campaign_name", ""), "ad_id": e["id"],
                    "ad_name": e.get("name", ""), "creative_id": e.get("creative_id", ""),
                    "spend": 0.0, "results": 0.0, "imp_h1": 0.0, "clk_h1": 0.0, "imp_h2": 0.0, "clk_h2": 0.0, "frequency": 0.0})
                ad["spend"] += num(e.get("amount_spent"))
                if isinstance(e.get("amount_spent"), dict):
                    ad["currency"] = e["amount_spent"].get("unit") or ad["currency"]
                ad[f"imp_{half}"] += num(e.get("impressions"))
                ad[f"clk_{half}"] += num(e.get("link_click"))
                res = e.get("results") or {}
                ad["goal"] = res.get("indicator") or ad["goal"]
                # The first value is Meta's default window (with view-through); the 7-day click one is the judge.
                values = res.get("values") or []
                v = next((v for v in values if "7d_click" in (v.get("attribution_windows") or [])), None)
                ad["results"] += num((v or (values[0] if values else {})).get("value"))
                # Frequency is not additive across windows; the second half is the more recent reading.
                if half == "h2" or not ad["frequency"]:
                    ad["frequency"] = num(e.get("frequency")) or ad["frequency"]

    ads = {k: ad for k, ad in ads.items() if ad["imp_h1"] + ad["imp_h2"] >= MIN_IMP}
    for ad in ads.values():
        ad["market"] = markets.get(ad["account"], ad["account"])
        c = creatives.get(ad.pop("creative_id"), {})
        afs = c.get("asset_feed_spec") or {}
        hashes = sorted(i["hash"] for i in afs.get("images", []) if i.get("hash"))
        ad["image_hash"] = c.get("image_hash") or "+".join(hashes)
        videos = afs.get("videos") or []
        ad["video_id"] = "" if ad["image_hash"] else (c.get("video_id") or (videos[0].get("video_id") if videos else ""))

    with open(a.out, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(ads.values())
    missing = sum(1 for ad in ads.values() if not ad["image_hash"] and not ad["video_id"])
    print(f"{len(ads)} ads with {MIN_IMP}+ impressions -> {a.out}; {missing} without a creative asset key")


if __name__ == "__main__":
    main()
