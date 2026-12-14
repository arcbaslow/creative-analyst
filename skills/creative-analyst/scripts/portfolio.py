# /// script
# requires-python = ">=3.10"
# dependencies = ["pillow"]
# ///
import argparse
import csv
import json
import math
import statistics
from collections import defaultdict
from pathlib import Path

from PIL import Image

MIN_JUDGE = 20
WIN_MARGIN = 0.2
FATIGUE_DROP = 0.2
FATIGUE_MIN_IMP = 1000
FATIGUE_MIN_CLICKS = 100
LOSERS_PER_MARKET = 3
DELIVERY_GOALS = {"reach", "estimated_ad_recallers", "video_thruplay_watched_actions", "thruplay", "video_view",
                  "link_click", "landing_page_view", "omni_landing_page_view", "impressions", "post_engagement"}


def dhash(path: Path) -> int:
    px = Image.open(path).convert("L").resize((9, 8), Image.LANCZOS).tobytes()
    return int("".join("1" if px[r * 9 + c] > px[r * 9 + c + 1] else "0" for r in range(8) for c in range(8)), 2)


def thumbnail_groups(rows, thumbs):
    """Group distinct nonzero hashes by connectivity and check pairwise agreement."""
    if not thumbs or not thumbs.is_dir():
        return []
    videos = defaultdict(set)
    for row in rows:
        if row.get("video_id") and not row.get("image_hash"):
            videos[row["video_id"]].add(row["ad_id"])
    files = defaultdict(list)
    for path in thumbs.iterdir():
        if path.stem in videos and path.is_file():
            files[path.stem].append(path)
    ads_by_hash = defaultdict(set)
    for video, paths in files.items():
        if len(paths) == 1:  # No evidence for preferring one local thumbnail over another.
            h = dhash(paths[0])
            if h:
                ads_by_hash[h].update(videos[video])

    hashes = sorted(ads_by_hash)
    parent = {h: h for h in hashes}
    degree = dict.fromkeys(hashes, 0)

    def root(h):
        while h != parent[h]:
            parent[h] = parent[parent[h]]
            h = parent[h]
        return h

    # Compare each distinct pair once, retaining only degrees and component membership.
    for i, h in enumerate(hashes):
        for j in range(i):
            other = hashes[j]
            if (h ^ other).bit_count() <= 6:
                parent[root(h)] = root(other)
                degree[h] += 1
                degree[other] += 1
    components = defaultdict(list)
    for h in hashes:
        components[root(h)].append(h)
    groups = []
    for members in components.values():
        ids = sorted(set().union(*(ads_by_hash[h] for h in members)))
        if len(ids) > 1:
            groups.append((ids, all(degree[h] == len(members) - 1 for h in members)))
    return groups


def num(r: dict, k: str) -> float:
    try:
        return float(r.get(k) or 0)
    except ValueError:
        return 0.0


def read_mmp(path, judge, parser):
    columns = list(dict.fromkeys(["installs", *judge]))
    totals = {}
    incomplete = set()
    with open(path, encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        headers = reader.fieldnames or []
        for column in ["ad_id", *columns]:
            if headers.count(column) != 1:
                parser.error(f"MMP CSV requires exactly one {column!r} header")
        for row in reader:
            ad_id = row["ad_id"]
            if not ad_id or not ad_id.strip():
                continue  # Unattributable, e.g. iOS without an ad ID.
            counts = totals.setdefault(ad_id, defaultdict(int))
            for column in columns:
                raw = (row[column] or "").strip()
                if not raw.isascii() or not raw.isdecimal():
                    if judge and column == judge[0]:
                        incomplete.add(ad_id)
                        continue
                    parser.error(f"MMP row {reader.line_num}: {column!r} must be a nonnegative integer")
                counts[column] += int(raw)
    return totals, incomplete


def main() -> None:
    ap = argparse.ArgumentParser(description="Rank Meta creatives across accounts and markets.")
    ap.add_argument("meta_csv")
    ap.add_argument("--mmp", help="CSV with ad_id and event columns from AppsFlyer or another MMP")
    ap.add_argument("--judge", default="", help="comma-separated MMP event columns, the first one ranks, the rest are shown")
    ap.add_argument("--thumbs", help="folder of <video_id>.jpg thumbnails for similarity review")
    ap.add_argument("--out", default="portfolio")
    a = ap.parse_args()

    rows = list(csv.DictReader(open(a.meta_csv, encoding="utf-8", newline="")))
    judge = [j.strip() for j in a.judge.split(",") if j.strip()] if a.mmp else []
    mmp, incomplete = read_mmp(a.mmp, judge, ap) if a.mmp else ({}, set())
    groups = thumbnail_groups(rows, Path(a.thumbs) if a.thumbs else None)
    rank_by = judge[0] if judge else "results"
    shown = list(dict.fromkeys(["installs", *judge])) if a.mmp else ["results"]

    ads = []
    for r in rows:
        imp1, imp2 = num(r, "imp_h1"), num(r, "imp_h2")
        goal = (r.get("goal") or "").split(":")[-1].replace("offsite_conversion.", "")
        ad = {"account": r["account"], "market": (r.get("market") or r["account"]) + (f" / {goal}" if goal else ""),
              "goal": goal, "currency": r.get("currency", ""), "ad_id": r["ad_id"], "ad_name": r.get("ad_name", ""),
              "concept": r.get("image_hash") or f"ad:{r['ad_id']}", "spend": num(r, "spend"), "results": num(r, "results"),
              "frequency": num(r, "frequency"), "imp_h1": imp1, "imp_h2": imp2, "clk_h1": num(r, "clk_h1"),
              "ctr_h1": num(r, "clk_h1") / imp1 if imp1 else None, "ctr_h2": num(r, "clk_h2") / imp2 if imp2 else None,
              "matched": not a.mmp or (r["ad_id"] in mmp and r["ad_id"] not in incomplete)}
        for k in shown if a.mmp else []:
            ad[k] = mmp.get(r["ad_id"], {}).get(k, 0.0)
        ads.append(ad)

    report = {"rank_by": rank_by, "shown": shown, "markets": [], "losers": [], "winners": [], "fatigue": [], "tracking": []}
    for market in sorted({x["market"] for x in ads}):
        m_ads = [x for x in ads if x["market"] == market]
        currencies = {x["currency"] for x in m_ads}
        if len(currencies) > 1:
            raise SystemExit(f"{market} mixes currencies {sorted(currencies)}; split it into one market per currency")
        spend = sum(x["spend"] for x in m_ads)
        # Ads without an MMP row would add spend with zero conversions and make every matched ad look cheaper,
        # so the market CPA is taken over matched ads only and the unmatched share is reported instead.
        matched = [x for x in m_ads if x["matched"]]
        m_spend = sum(x["spend"] for x in matched)
        conv = sum(x[rank_by] for x in matched)
        cpa = m_spend / conv if conv else None
        report["markets"].append({"market": market, "currency": currencies.pop(), "ads": len(m_ads), "spend": spend,
                                  **{k: sum(x[k] for x in matched) for k in shown}, "cpa": cpa,
                                  "unmatched_spend": 1 - m_spend / spend if spend else 0.0})
        if a.mmp and incomplete:
            invalid_spend = sum(x["spend"] for x in m_ads if x["ad_id"] in incomplete)
            report["markets"][-1]["invalid_judge_spend"] = invalid_spend / spend if spend else 0.0
        for x in m_ads:
            x["share"] = x["spend"] / spend if spend else 0.0
            x["cpa"] = x["spend"] / x[rank_by] if x["matched"] and x[rank_by] else None
            x["gap"] = x["cpa"] / cpa - 1 if x["cpa"] and cpa else None
            x["scored"] = x["gap"] is not None and x[rank_by] >= MIN_JUDGE and x["goal"] not in DELIVERY_GOALS
            x["excess"] = x["spend"] - x[rank_by] * cpa if x["scored"] else None
        losers = sorted((x for x in m_ads if x["scored"] and x["gap"] >= max(WIN_MARGIN, 2 / math.sqrt(x[rank_by]))),
                        key=lambda x: -x["excess"])
        report["losers"] += losers[:LOSERS_PER_MARKET]

    # An ad loses or wins only past both the margin and two standard errors of a Poisson count (CPA noise at
    # 20 events is about 22%). A concept wins when it clears that bar in every market where it passed the gate.
    by_concept = defaultdict(list)
    for x in ads:
        if x["scored"]:
            by_concept[x["concept"]].append(x)
    for key, xs in by_concept.items():
        if all(x["gap"] <= -max(WIN_MARGIN, 2 / math.sqrt(x[rank_by])) for x in xs):
            report["winners"].append({"concept": key, "markets": sorted({x["market"] for x in xs}), "ads": len(xs),
                                      "median_gap": statistics.median(x["gap"] for x in xs),
                                      "example_ad": max(xs, key=lambda x: x["spend"])["ad_name"]})
    report["winners"].sort(key=lambda w: (-len(w["markets"]), w["median_gap"]))

    by_id = {x["ad_id"]: x for x in ads}
    report["thumbnail_review"] = []
    for ids, pairwise in groups:
        members = [{k: by_id[ad][k] for k in ("ad_id", "market", "gap", "scored")} for ad in ids]
        report["thumbnail_review"].append({"agreement": "pairwise" if pairwise else "ambiguous bridge",
                                           "members": members})

    for x in ads:
        # Ramping ads (first half far smaller than the second) and thin first halves read as fatigue by accident.
        if (x["ctr_h1"] and x["ctr_h2"] is not None and x["share"] >= 0.02 and x["clk_h1"] >= FATIGUE_MIN_CLICKS
                and min(x["imp_h1"], x["imp_h2"]) >= FATIGUE_MIN_IMP and x["imp_h1"] >= x["imp_h2"] / 2):
            drop = 1 - x["ctr_h2"] / x["ctr_h1"]
            if drop >= FATIGUE_DROP:
                report["fatigue"].append({k: x[k] for k in ("market", "ad_name", "ad_id", "frequency", "share")}
                                         | {"ctr_drop": drop})
    report["fatigue"].sort(key=lambda f: -f["share"])

    if judge:
        # MMP-to-Meta ratios differ by account and objective (attribution windows, event mapping), so an ad is
        # flagged only when its ratio departs strongly from the median of its own market and goal.
        by_market = defaultdict(list)
        for x in ads:
            if x["results"] >= MIN_JUDGE and x["matched"]:
                by_market[x["market"]].append(x)
        for market, xs in by_market.items():
            ratios = [x[rank_by] / x["results"] for x in xs]
            if len(ratios) < 3:
                continue
            med = statistics.median(ratios)
            for x, r in zip(xs, ratios):
                if med and (r < med / 2 or r > med * 2):
                    report["tracking"].append({"market": market, "ad_name": x["ad_name"], "ad_id": x["ad_id"],
                                               "ratio": r, "median": med})

    keep = ("market", "ad_name", "ad_id", "concept", "spend", "share", *shown, "cpa", "gap", "excess", "frequency")
    report["losers"] = [{k: x[k] for k in keep} for x in report["losers"]]
    out = Path(a.out)
    out.with_suffix(".json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    out.with_suffix(".md").write_text(render(report, bool(a.mmp)), encoding="utf-8")
    print(f"{len(ads)} ads, {len(report['markets'])} markets, ranked by {rank_by}: "
          f"{len(report['losers'])} losers, {len(report['winners'])} winning concepts, "
          f"{len(report['fatigue'])} fatigue flags, {len(report['tracking'])} tracking flags -> {out.with_suffix('.md')}")


def money(v) -> str:
    if v is None:
        return "-"
    return f"{v:,.2f}" if v >= 1 else f"{v:.3g}"


def cell(v) -> str:
    return str(v).replace("|", r"\|")


def render(r: dict, has_mmp: bool) -> str:
    k, shown = r["rank_by"], r["shown"]
    head = "| Market | Currency | Ads | Spend | " + " | ".join(shown) + " | CPA |" + (" Uncovered MMP spend, % |" if has_mmp else "")
    lines = [f"### Creative portfolio, ranked by {k}", "", head, "|---" * head.count(" | ") + "|---|"]
    for m in r["markets"]:
        lines.append(f"| {m['market']} | {m['currency']} | {m['ads']} | {m['spend']:,.0f} | "
                     + " | ".join(f"{m[c]:,.0f}" for c in shown) + f" | {money(m['cpa'])} |"
                     + (f" {m['unmatched_spend']:.0%} |" if has_mmp else ""))
    for m in r["markets"]:
        if m.get("invalid_judge_spend"):
            lines += ["", f"{m['market']}: incomplete {k} counts account for {m['invalid_judge_spend']:.1%} of total spend."]
    lines += ["", f"#### Spending above market CPA by {WIN_MARGIN:.0%} and two standard errors (gate {MIN_JUDGE} {k}, conversion goals, top {LOSERS_PER_MARKET} per market)", "",
              "| Market | Ad | Spend share | " + " | ".join(shown) + " | CPA | Gap | Spend above market CPA | Frequency |",
              "|---" * (7 + len(shown)) + "|"]
    lines += [f"| {x['market']} | {cell(x['ad_name'])} | {x['share']:.1%} | " + " | ".join(f"{x[c]:,.0f}" for c in shown)
              + f" | {money(x['cpa'])} | +{x['gap']:.0%} | {x['excess']:,.0f} | {x['frequency']:.1f} |" for x in r["losers"]]
    lines += ["", f"#### Concepts below market CPA by {WIN_MARGIN:.0%} and two standard errors everywhere they passed the gate", "",
              "| Concept | Markets | Ads | Median gap | Example ad |", "|---|---|---|---|---|"]
    lines += [f"| `{w['concept'][:14]}` | {', '.join(w['markets'])} | {w['ads']} | {w['median_gap']:.0%} | {cell(w['example_ad'])} |"
              for w in r["winners"][:15]]
    if r["thumbnail_review"]:
        lines += ["", "#### Similar thumbnails for video review",
                  "", "Verify the underlying cuts before transferring a finding across ads.",
                  "", "| Group | Thumbnail agreement | Ad | Market | CPA gap (gated ads) |",
                  "|---|---|---|---|---|"]
        for group, candidate in enumerate(r["thumbnail_review"], 1):
            for member in candidate["members"]:
                gap = f"{member['gap']:+.0%}" if member["scored"] else "-"
                lines.append(f"| {group} | {candidate['agreement']} | {cell(member['ad_id'])} | "
                             f"{cell(member['market'])} | {gap} |")
    lines += ["", f"#### CTR down {FATIGUE_DROP:.0%}+ from the first half to the second", "",
              "| Market | Ad | CTR drop | Frequency | Spend share |", "|---|---|---|---|---|"]
    lines += [f"| {f['market']} | {cell(f['ad_name'])} | {f['ctr_drop']:.0%} | {f['frequency']:.1f} | {f['share']:.1%} |" for f in r["fatigue"]]
    if r["tracking"]:
        lines += ["", "#### MMP and Meta disagree", "", f"| Market | Ad | {k} per Meta result | Market median |", "|---|---|---|---|"]
        lines += [f"| {t['market']} | {cell(t['ad_name'])} | {t['ratio']:.3f} | {t['median']:.3f} |" for t in r["tracking"]]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    main()
