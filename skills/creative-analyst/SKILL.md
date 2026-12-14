---
name: creative-analyst
description: "Audit of paid-social ad creatives on Meta, for one account or a portfolio of accounts and markets: ranks creatives by spend share and CPA gap past a volume gate, groups the same creative across accounts into concepts, judges them by MMP events (AppsFlyer) or downstream conversions from the product analytics source, reads hook and retention for video, checks every placement image against the Reels and Stories safe zones, runs a predicted attention map on images and early video frames, and lays out one board per creative in Figma with findings (element, problem, evidence, fix, priority). Use for creative audit, creative analysis, why an ad underperforms, hook rate, safe zones, attention heatmap, creative fatigue, and before briefing the next round of creatives."
argument-hint: "[Meta ad account] [optional: campaigns or ads]"
---

Five to eight creatives per run, every finding backed by numbers. Meta exposes no tap positions on a creative: the heatmap on the board is a predicted attention map, labelled as one, and it did not predict placement CTR in validation, so it never carries a finding.

## Before the first call
- Ad account ID: from the user or the project's notes. Project rules in the repo's `CLAUDE.md` or `AGENTS.md` override this skill. The account is read-only here: no edits to ads, creatives, budgets or statuses.
- Tools: the official Meta Ads MCP, the Figma MCP with write access, FFmpeg, and `uv`. The scripts sit in `scripts/` under this skill's base directory; run them with `uv run "<base dir>/scripts/<name>.py"` (quoted: the path often has spaces), which installs their dependencies. Without the Figma MCP, stop and say so. A browser tool is optional, for the safe-zone spec check.
- Downstream source: for apps, the AppsFlyer MCP when it is connected (`fetch_aggregated_data`, `get_creative_performance`) or an AppsFlyer export; for web, GA4, Amplitude, Mixpanel or the backend, with the creatives' UTM parameters. Without one, the run judges by platform conversions only and says so on every board.
- Scope: one account and 5-8 creatives runs the steps under Run. Several accounts or markets, or "all our creatives", runs Portfolio mode first and then the Run steps only for the creatives it surfaces.
- The attention script installs DeepGaze from its GitHub repository on first run. The repository carries no license file, so the user installs it for their own use; nothing from it is bundled here.

## Window
The last 30 whole days in the account's time zone, ending yesterday, the same dates in every query. Platform conversions use the 7-day click window: the default setting adds view-through conversions, which on a broad audience can be a large share of the total. Say so when the ad sets use a different attribution setting.

## Run
1. **Rank.** `ads_get_ad_entities` at ad level, sorted by spend: spend, impressions, frequency, link clicks, clicks, the result and its 7-day click value, the video fields, `creative_id`. Keep ads whose result is the conversion the account optimises for; ads on other goals (ThruPlay, reach) are ranked separately and judged on their own goal. Gate: at least 20 conversions in the window, otherwise the ad is listed as noise and gets no verdict. Score = spend share × CPA gap to the account CPA, which is total spend divided by total conversions of the ads sharing that goal, in the same window. Pick 4-6 by score plus 1-2 winners as the reference, one line on why each.
2. **Downstream judge.** Read each creative's `url_tags` and query the downstream source by the parameter that carries the ad (`utm_content`, `utm_term`, or the ad ID macro). Report downstream conversions and CPA next to Meta's, and the ratio between them. A stable ratio across ads confirms the ranking; an ad whose ratio breaks from the rest is a tracking finding, not a creative one. If some creatives carry no ad-level parameter, say which.
3. **Creative files.** `ads_get_creatives` with `asset_feed_spec`: placement-customised ads hold one asset per placement in `asset_customization_rules`, so the image or video shown in Stories and Reels differs from the feed one. Download each asset: images through `ads_get_ad_images` with `download_url`, videos through `ads_get_ad_videos` with `download_hd_url`. When the video URL is null (the app has no access to the source), ask the user for the files. Record each asset's pixel size and aspect.
4. **Placement mix.** `ads_get_ad_entities` with `publisher_platform` and `platform_position` breakdowns: impressions, link clicks, spend per placement. A safe-zone problem weighs by the share of impressions in Stories and Reels; a placement whose link CTR sits far below the ad's other placements is where to look first.
5. **Safe zones.** Meta's ads guide for Instagram Stories and Reels: keep 14% of the top, 35% of the bottom and 6% of each side free of text, logos and key elements, aspect tolerance 1% (checked 26.11.2026). Recheck the spec page once per run; without a browser, use these numbers and write on the board that the spec was not rechecked. Overlay the zones on every 9:16 asset and name each element inside them (headline, CTA, offer, logo, legal line); `uv run "<base dir>/scripts/elements.py" <images...>` finds text, CTA, offer, legal and face boxes with OCR (Russian and English; Kazakh-specific letters are not read), check its output against the image before quoting it. An asset assigned to Stories or Reels that is outside 9:16 by more than the 1% tolerance is a finding by itself; feed assets are checked against their own placement's ratios.
6. **Video.** `uv run "<base dir>/scripts/frames.py" <video> <out_dir>` takes frames at 0, 1, 3 and 6 s and at 25, 50, 75 and 95%. From the ad-level fields: 2-second continuous plays, plays at 25-100% and ThruPlays, each divided by impressions; hook rate here means 2-second continuous plays per impression. The Meta Ads MCP does not expose the per-second play curve (`video_play_curve_actions`) and offers 3-second plays only above ad level; quartile counts blend every placement version of the video, so say which versions ran. Read the frames for when the product, the offer and the CTA first appear, and where the drop between quartiles lines up with what is on screen.
7. **Predicted attention.** `uv run "<base dir>/scripts/attention.py" <out_dir> <images...>` on each 9:16 and feed asset and on the 0, 1, 3 and 6 s frames. It writes a heatmap PNG per image and, for 9:16 images, the share of predicted attention inside each covered zone next to the same share for the model's centre-bias prior alone (about a fifth of the mass, mostly in the bottom zone). The map is illustration, not evidence: in the one test run on it (statics only, 26.11.2026), the covered-zone share showed no negative relation with Stories and Reels CTR relative to feed (see README, Validation). A safe-zone finding rests on the element positions from step 5 and the placement numbers from step 4; never cite the attention share as its evidence.
8. **Fatigue.** `ads_insights_performance_trend` at ad level: a winner whose cost per result is rising (the tool marks the trend BAD), together with rising frequency or CPM, is a refresh signal, reported as such. A rising cost per result alone, with flat frequency, points at the audience or the auction first.
9. **Figma.** One board per creative in a new file: header (ad name, campaign, goal, window), one KPI card per number (spend, share, conversions and CPA from both sources, link CTR, frequency, Stories and Reels share), the assets at placement aspect with the safe-zone overlay, the attention heatmaps, the placement table, and for video the frame strip and the plays-per-impression bars. Findings go on the board last.
10. **Findings.** Each one gives the element, what it does to the ad, the evidence (numbers, placement, window), the fix and a priority from P1 to P3. P1 is money: a CPA gap, a broken asset in a high-share placement, a tracking break.

## Portfolio mode
For many accounts or markets at once. Compare only creatives that optimise for the same result in the same market: purchase, ThruPlay, install and lead campaigns never share a CPA.

1. **Accounts and markets.** `ads_get_ad_accounts`, keep the accounts the user named, and map each to a market (country or vertical) from the user or the account name. An account that serves several countries is one market here; say so in the report.
2. **Meta, two halves.** Split the window into two equal halves. For each account and half, `ads_get_ad_entities` at ad level with fields `id, name, account_id, campaign_name, creative_id, amount_spent, impressions, link_click, frequency, results`, `action_attribution_windows: ["7d_click"]`, no impression filter (the next step drops ads under 2,000 impressions over the whole window), and pagination to the end. Large outputs are saved to files: keep every path. Then `ads_get_creatives` for the creative IDs with `image_hash, video_id, thumbnail_url, asset_feed_spec`, and save each video's thumbnail as `thumbs/<video_id>.jpg`.
3. **meta.csv.** `uv run "<base dir>/scripts/meta_to_csv.py" --h1 <first-half files> --h2 <second-half files> --creatives <files> --market <account>=<market> ...`. It sums spend, 7-day click results, impressions and clicks per ad, keeps the result type as `goal` and the spend currency, drops ads under 2,000 impressions, and takes the image hashes (or the video ID) as the creative key.
4. **mmp.csv** (apps). With the AppsFlyer MCP: read the live schema of `fetch_aggregated_data`, then query per app (at most 10 apps and 4 groupings per request, 20 requests a minute) filtered to Meta (`facebook_int`) and the window, grouped by the ad ID that AppsFlyer receives from Meta, with installs and the judge events (unique users), for example `order_done` and `first_order_done`. Write one row per ad: `ad_id,installs,<event>,...`. Without the MCP, ask for an AppsFlyer export grouped by ad ID with the same columns. Write in the report whether events are counted by install date or event date; with install-date cohorts, end the window at least 7 days before today so the events have time to happen. iOS installs under SKAdNetwork or without ATT consent carry no ad ID, so iOS spend shows up as unmatched; say which share of spend that is. If AppsFlyer's ad IDs miss most of Meta's spend outside iOS, stop and say so: the join is the judge.
5. **Report.** `uv run "<base dir>/scripts/portfolio.py" meta.csv --mmp mmp.csv --judge order_done,first_order_done --thumbs thumbs --out portfolio`. The first judge event ranks and the others are shown next to it; without `--mmp` it ranks on Meta results. A market mixing currencies stops the run. It writes `portfolio.md` and `portfolio.json`:
   - per market and goal: currency, spend, installs and judge events, CPA over ads with an MMP row, and the share of spend without one;
   - spending above market CPA: up to three ads per market with 20+ judge events whose CPA is above market by both 20% and two standard errors (2/√events), ordered by spend above market CPA; reach, ThruPlay, link-click and landing-page goals are left out;
   - concepts below market CPA by the same bar in every market where they passed the gate, multi-market concepts first. Exact image hashes group ads across accounts. Other ads rank individually;
   - similar video thumbnails with per-ad CPA gaps. A pairwise group has all dHashes within six bits of each other. An ambiguous bridge includes at least one more distant pair. Check the underlying cuts before transferring a finding. Missing, zero-hash or multiple local thumbnails supply no match;
   - CTR down 20% or more from the first half to the second, for ads with 2%+ of market spend, 100+ first-half link clicks, 1,000+ impressions in each half and no ramp-up (first-half impressions at least half the second's);
   - MMP and Meta disagreeing: ads whose judge-event-per-Meta-result ratio is under half or over double the median of their market and goal.
6. **Findings.** Read the report against the account context, then run Run steps 3-10 for the top losers, the winning concepts and the fatigued ads (at most 10 boards). A tracking disagreement is reported as a measurement finding before any creative verdict on that ad.

## Output
The Figma file link and a Markdown report where the user keeps project notes, or `creative-audit-<date>.md` in the working directory, written in the user's language. Chat gets the top three findings, one line each. The report never holds download URLs, tokens or user data.

```markdown
### Creative audit, <date>

| Parameter | Value |
|---|---|
| Window | <dates, time zone> |
| Ad account | `<id>` |
| Attribution | 7-day click |
| Downstream source | <GA4 / Amplitude / none, unit, UTM parameter> |
| Figma | <link> |

| Creative | Spend, share | Conversions Meta / downstream | CPA Meta / downstream | Link CTR | Stories and Reels share | Why picked |
|---|---|---|---|---|---|---|

#### <creative>
| # | Element | What happens | Evidence | Fix | Priority |
|---|---|---|---|---|---|

#### Not checked
```
