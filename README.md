# Creative Analyst

A Claude Code skill that audits Meta ad creatives and lays out the evidence in Figma.

[![MIT license](https://img.shields.io/badge/license-MIT-475569)](LICENSE)

The skill ranks creatives by spend share and CPA gap through the official Meta Ads MCP, checks each one against downstream conversions in your analytics, pulls every placement asset, overlays the Reels and Stories safe zones, runs a predicted attention map on images and early video frames, and builds one Figma board per creative: KPIs, assets, heatmaps, placement mix, retention bars for video, and findings with a priority.

## Use cases

### Find which creative costs money

You ask: "Audit the creatives in our Meta account." The skill ranks ads by spend share times CPA gap, drops the ones with too few conversions to judge, and checks the ranking against account opens or purchases in GA4 by UTM. You get four to six creatives plus one or two winners as the reference, each with Meta and downstream CPA side by side.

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
- For attention maps: [DeepGaze](https://github.com/matthias-k/DeepGaze), installed by `uv` on first run along with PyTorch and about 2 GB of model weights. CPU is enough; on Linux the default PyTorch wheel also pulls CUDA packages. The DeepGaze repository has no license file; check its terms before commercial use.
- Optional: GA4, Amplitude or Mixpanel with UTM parameters on the ads, for the downstream check.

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

The first run, on 26.11.2026, used static ads from 11 Meta ad accounts (finance and retail in Kazakhstan) over six months. At 2,000 impressions per side: 102 images in 9 accounts, Spearman +0.23, 95% CI 0.01 to 0.39, verdict fail. At the default 3,000: 89 images, +0.10, CI -0.06 to 0.23, verdict insufficient. Neither run shows the negative relation the layer would need. It does not test gaze accuracy or video.

## What it does not do

It never edits ads, creatives, budgets or statuses. It does not measure real taps on a creative, and it does not cover TikTok or Google yet.

## License

[MIT](LICENSE)
