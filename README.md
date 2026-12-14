# Creative Analyst

A Claude Code skill that audits Meta ad creatives and lays out the evidence in Figma.

[![MIT license](https://img.shields.io/badge/license-MIT-475569)](LICENSE)

The skill ranks creatives by spend share and CPA gap through the official Meta Ads MCP, checks each one against downstream conversions in your analytics, pulls every placement asset, overlays the Reels and Stories safe zones, runs a predicted attention map on images and early video frames, and builds one Figma board per creative: KPIs, assets, heatmaps, placement mix, retention bars for video, and findings with a priority.

## Use cases

### Find which creative costs money

You ask: "Audit the creatives in our Meta account." The skill ranks ads by spend share times CPA gap, drops the ones with too few conversions to judge, and checks the ranking against account opens or purchases in GA4 by UTM. You get four to six creatives plus one or two winners as the reference, each with Meta and downstream CPA side by side.

### Rank creatives across markets

You ask: "Which creatives work across our country accounts?" The skill pulls every ad in the accounts you name for two halves of the window, joins AppsFlyer events by ad ID (through the AppsFlyer MCP or an export), and ranks within each market and optimisation goal. Exact image hashes group winning images across markets. Similar video thumbnails appear separately for review with per-ad CPA gaps. Verify the cuts before transferring a finding. You also get ads spending above market CPA, CTR drops between the halves, and ads where AppsFlyer and Meta disagree. The top findings then get boards.

```text
uv run skills/creative-analyst/scripts/meta_to_csv.py --h1 h1_*.json --h2 h2_*.json --creatives creatives.json --market 123=KZ 456=UZ
uv run skills/creative-analyst/scripts/portfolio.py meta.csv --mmp mmp.csv --judge order_done,first_order_done --thumbs thumbs
```

`mmp.csv` holds `ad_id,installs` plus one column per judge event; the first event ranks. Use nonnegative whole counts (including explicit zero). If any row for an ad lacks a valid ranking count, the report excludes that entire ad from MMP coverage, just as it excludes ads without a matching ID. Valid repeated rows for an ad are summed. Invalid display-only counts produce a CSV error. Without `--mmp` the report ranks on Meta results.

### See what the Reels UI hides

You ask: "Is our Stories version readable?" The skill reads which image or video runs in Stories and Reels, overlays Meta's 14% top, 35% bottom and 6% side zones, and names what sits under them: headline, CTA, offer, logo, legal line. It weighs the problem by the share of impressions those placements get and their link CTR next to feed.

### Explain where a video loses people

You ask: "Why does the 30-second cut drop off?" The skill takes frames at 0, 1, 3, 6 seconds and at each quartile, lines them up with plays per impression, and shows when the offer first appears against where viewers leave.

## Why it is built this way

- Meta does not report where on a creative people tap. The heatmap is a prediction from a saliency model and is labelled as one. It failed the one test run on it (see Validation), so the board keeps the map as an illustration and findings rest on element positions and placement numbers.
- Rankings use the 7-day click window. The default setting adds view-through conversions.
- Placement-customised ads run different assets in feed, Stories and Reels. The skill reads each one instead of the thumbnail.
- The Meta Ads MCP does not expose the per-second play curve, and quartile counts blend every version of a video. The board says so.

## What you need

- Claude Code with the official Meta Ads MCP and the Figma MCP (write access).
- FFmpeg, git and [uv](https://docs.astral.sh/uv/) on PATH.
- For attention maps: [DeepGaze](https://github.com/matthias-k/DeepGaze), installed by `uv` on first run along with PyTorch and about 2 GB of model weights. CPU is enough; on Linux the default PyTorch wheel also pulls CUDA packages. The DeepGaze repository has no license file; check its terms before commercial use. `elements.py` downloads EasyOCR's Russian and English models on first run, and `validation/scorer.py` downloads OpenAI CLIP RN50x64 (1.3 GB).
- Optional: GA4, Amplitude or Mixpanel with UTM parameters on the ads, for the downstream check. For apps, the [AppsFlyer MCP](https://mcp.appsflyer.com) or an AppsFlyer export grouped by ad ID.

## Installation

```text
/plugin marketplace add arcbaslow/creative-analyst
/plugin install creative-analyst@creative-analyst
```

## Usage

```text
/creative-analyst:creative-analyst act_1234567890
```

Or in plain words: "audit our Meta creatives", "check the Stories versions against safe zones".

## Validation

The test asks one question about static ads: does more predicted attention under the Stories and Reels interface go with lower CTR in those placements relative to Instagram feed?

```text
uv run skills/creative-analyst/scripts/attention.py out img/*.png > attention.json
uv run validation/validate.py ads.csv attention.json [min impressions per side, default 3000]
```

`ads.csv` needs the columns `account,image_path,feed_impr,feed_clicks,vert_impr,vert_clicks`, one row per ad: Instagram feed impressions and link clicks, the sum over Instagram and Facebook Stories and Reels, and the path of the 9:16 image shown there, written the same way as in `attention.json`. Ads that share an image are pooled into one observation. Both sides are centred on their account's median, and the 95% interval comes from resampling whole accounts. It passes only on a Spearman of -0.2 or lower with the interval below zero, on 100+ images from accounts with 3+ images.

The first run, on 26.11.2026, used static ads from 11 Meta ad accounts (finance and retail in Kazakhstan) over six months. At 2,000 impressions per side: 102 images in 9 accounts, Spearman +0.23, 95% CI 0.01 to 0.39, verdict fail. At the default 3,000: 89 images, +0.10, CI -0.06 to 0.23, verdict insufficient. Neither run shows the negative relation the layer would need. It does not test gaze accuracy.

`validation/validate_video.py` runs the same test for video: how focused the predicted attention is over the first 1.5 s (mean entropy of the map over four frames) against the 2-second play rate in Stories and Reels.

```text
k=0; for t in 0.04 0.5 1 1.5; do ffmpeg -v error -ss $t -i <video_id>.mp4 -frames:v 1 frames/<video_id>_f$k.jpg; k=$((k+1)); done
uv run skills/creative-analyst/scripts/attention.py out frames/* > frames.json
uv run validation/validate_video.py videos.csv frames.json [min vertical impressions, default 3000]
```

`videos.csv` needs `account,video_id,vert_impr,vert_2s`. The same accounts held few vertical videos, all in 2 accounts. At 3,000 impressions: 28 videos, within-account Spearman +0.10 for entropy and +0.03 for the covered-zone share. At 2,000: 29 videos, +0.01 and -0.02. Verdict insufficient both times; with 2 accounts the interval is not meaningful.

`validation/scorer.py` asks the broader question: can any of these features predict a creative's Stories and Reels CTR, or its ratio to feed CTR, in an account the model has not seen?

```text
uv run skills/creative-analyst/scripts/elements.py img/*.png > elements.json
uv run validation/scorer.py ads.csv attention.json elements.json [min impressions per side, default 3000]
```

It fits ridge models on four feature sets: attention zones; element areas and whether each element's centre sits in the top or bottom covered zone (from `elements.py`); those plus the predicted attention on each element; and CLIP image embeddings. Each model is trained on all accounts but one and scored on the held-out one. Targets and features are centred on their account's median, so the baseline is the account median and scores R² 0. The interval resamples accounts over the fixed out-of-account predictions; it shows how the result varies across accounts, not refit uncertainty. On the 102 images above (2,000 impressions per side, 9 accounts):

| Features | Stories and Reels CTR: R², Spearman (95% CI) | Ratio to feed CTR: R², Spearman |
|---|---|---|
| Attention zones | -0.09, -0.21 (-0.39 to -0.11) | -0.01, +0.15 |
| Elements | -0.01, +0.17 (-0.08 to 0.37) | -0.29, -0.03 |
| Elements + attention on them | -0.05, +0.23 (-0.03 to 0.49) | -0.45, -0.10 |
| CLIP embedding, 10 components | +0.04, +0.26 (0.14 to 0.36) | -0.15, -0.39 |

Only the CLIP embedding beat the account median, for Stories and Reels CTR, and barely. No feature set predicted the ratio to feed CTR. The look of a creative carries a small signal; the predicted-attention features add none.

A better gaze model did not change that. DeepGaze MSDB's dataset parameters were adapted on mobile UI and poster screenshots from UEyes (Jiang, Leiva, Tavakoli, Houssel, Kylmälä, Oulasvirta, CHI 2023; [Zenodo 8010312](https://zenodo.org/records/8010312), CC BY 4.0): 159 training and 54 test screenshots from the dataset's own split, each blob in the 3-second fixation maps taken as one fixation, at most 300 fixations per image, 35 pixels per degree. The epoch (8) was picked where the training-set score had plateaued; the test screenshots were used only for the final comparison. On them, information gain over a centre bias fitted on the training fixations went from -0.20 bits per fixation (stock model) to +0.34 (adapted). With the adapted model the static test still failed (2,000 impressions, within-account Spearman +0.18, CI -0.11 to 0.38) and the scorer's attention features still did worse than the account median. `attention.py --head <weights>` loads such an adapted head; the weights are not shipped, because DeepGaze carries no licence.

## What it does not do

It never edits ads, creatives, budgets or statuses. It does not measure real taps on a creative, and it does not cover TikTok or Google yet.

## License

[MIT](LICENSE)
