# Data formats

## Contents

1. Judge file
2. Pairs file (variant ranking)
3. History CSV
4. Targets
5. The data folder
6. View goals, edits and checkpoints

## 1. Judge file

One JSON file per judged video. Only `subscores` is required; everything else makes the forecast, the library and the report better.

```json
{
  "video_id": "draft-moka-pot-myth",
  "input": "video",
  "platform": "tiktok",
  "duration_s": 22,
  "caption": "Stop doing this with your moka pot",
  "audience": "home coffee beginners who own basic gear",
  "description": "22-second talking-head plus b-roll: claims the burnt taste is a heat problem, shows the fix, ends on a taste test.",
  "hook_summary": "0.0s close-up of a sputtering moka pot, text 'You're burning it', first words 'Your moka pot isn't bad, you are'.",
  "subscores": {
    "stop_power": 5.5,
    "hold": 4.5,
    "share_save": 5,
    "comment_trigger": 5,
    "rewatch_loop": 3,
    "audience_fit": 6
  },
  "reasons": {
    "stop_power": "Motion and sound from frame one, readable 3-word text, a direct challenge. First frame is dark.",
    "hold": "Three clear steps, taste test held to the end, but 6 seconds of b-roll with nothing new at 0:09."
  },
  "context": {
    "checked": true,
    "topic_momentum": 0,
    "related_activity": 1,
    "freshness": 0,
    "notes": "Two mid-size creators' moka pot fix videos did well this month; the angle is common.",
    "sources": ["platform search 'moka pot burnt', sorted by recent"]
  },
  "anchor_percentile": null,
  "flags": ["black_start"],
  "blind_spots": ["sound choice unknown: judged on the voice track only"],
  "fixes": [
    {"change": "Cut the b-roll at 0:09 to 2 seconds", "moves": "hold", "from": 4.5, "to": 5.5}
  ]
}
```

| Field | Notes |
|---|---|
| `video_id` | Give each post one stable, unique ID. Avoid slashes, colons, control characters and path components. |
| `input` | `video` (default), `script` or `storyboard`. Anything but `video` discounts the judgment's reliability. |
| `duration_s`, `caption`, `on_screen_text`, `transcript`, `music_id` | Optional original creative data. The first judge supplies these fields for matching. Use the ID of the actual sound. Leave unknown fields out. |
| `description`, `hook_summary` | Stored in the library card so the video can serve as an anchor later. Write them so a judge who has not seen the video can picture it. |
| `subscores` | 1 to 7, half points allowed, as defined in `rubric.md`. Missing dimensions are skipped and the weights are renormalised. |
| `reasons` | Evidence per dimension. Not used by the script; used by you in the report. |
| `context` | `checked: false` (or omitted) means context is treated as neutral and listed as a blind spot. Scores are -2 to +2. Nonzero scores require `checked: true` and a nonempty `sources` list. |
| `anchor_percentile` | 0 to 100, or `null`. Use 1 for the first percentile and 75 for the 75th. Only after comparing with the output of `vforecast.py anchors`. |
| `flags` | Flag ids from `analysis.json` that you confirmed matter. |
| `blind_spots` | What you could not perceive. Shown in the confidence note. |
| `fixes` | Use `forecast --edits` to compare proposed changes. Each fix needs `change`, `moves` and `to`. If included, `from` must match the original score. |

Several judge files passed to `forecast --judge a.json b.json c.json` are averaged per dimension. Use this only for independent judges.

For a blind backtest, add `"anon_id": "b007"` and leave out `context` and `anchor_percentile`.

## 2. Pairs file

```json
{
  "items": ["hook-A", "hook-B", "hook-C"],
  "comparisons": [
    {"a": "hook-A", "b": "hook-B", "winner": "hook-B", "margin": 2},
    {"a": "hook-B", "b": "hook-A", "winner": "hook-B", "margin": 1},
    {"a": "hook-A", "b": "hook-C", "winner": null},
    {"a": "hook-C", "b": "hook-A", "winner": null},
    {"a": "hook-B", "b": "hook-C", "winner": "hook-B", "margin": 1},
    {"a": "hook-C", "b": "hook-B", "winner": "hook-B", "margin": 1}
  ]
}
```

`margin` is 1 (slight), 2 (clear) or 3 (decisive). `winner: null` or `"tie"` records a tie. List each pair twice, once in each order.

## 3. History CSV

Use one row per published post from one account and platform at a consistent horizon. Separate organic from paid results. The parser matches these headers case-insensitively.

| Canonical | Recognised headers |
|---|---|
| `video_id` | video_id, id, video id, post id |
| `posted_at` | posted_at, date, posted, post time, publish time, published, created, create time, time, post date, publish date, date posted |
| `platform` | platform |
| Distribution flags | `is_ads`, `is_ad`, `is_boosted`, `boosted` or `distribution`. Use organic or paid consistently. Keep an unlabelled campaign separate when you know it was promoted. |
| `duration_s` | duration_s, duration, video duration, length, video length (seconds or m:ss) |
| `views` | views, video views, plays, play count, view count, video plays |
| `likes` | likes, like count, hearts |
| `comments` | comments, comment count |
| `shares` | shares, share count, sends |
| `saves` | saves, bookmarks, favorites, save count |
| `avg_watch_s` | avg_watch_s, average watch time, avg watch time, average view duration |
| `completion_rate` | completion_rate, completion rate, watched full video, watched full video (%), full watch rate |
| `hook_rate` | hook_rate, hook rate, 3s view rate, 3-second view rate, stayed to watch, viewed vs swiped away, thumbstop rate |
| `caption` | caption, title, description, video title, post caption |
| `on_screen_text`, `transcript`, `music_id` | on_screen_text or sticker_text, transcript, music_id or sound_id |
| `retention_pct` | Optional quoted JSON array of 2–61 measured percentages from 0 to 100, one per second starting at zero, e.g. `"[100,83,72,65]"` |
| `views_1h`, `views_3h`, `views_24h` | Cumulative plays at exactly 60, 180 and 1,440 minutes when available |
| `views_day0` | Separate posting-date observation before the day-one reading. Use the same daily sampling convention for the entire account. |
| `likes_24h`, `comments_24h`, `shares_24h`, `saves_24h` | Cumulative counts at the day-one checkpoint. Final engagement belongs in the unsuffixed fields. |
| `video_path` | video_path, file, path, video file, filename |

A row such as `clip01,2025-01-03,3530,4210` under `video_id,posted_at,views_24h,views` records 3,530 views at 24 hours and 4,210 at the agreed final horizon. Keep missing checkpoints blank. For updates and their replays, a logged snapshot overrides an imported count for the same ID and minute. Use `--map views_24h="24 hour plays"` to match another header. The update replay reads both sources without changing either.

**Before posting**, the pace signal reads the history CSV only. Include previous posts awaiting their final count. Each needs its own ID, publication date, duration and first-day views. Leave final views blank and rebuild the profile. For an eligible post from two to seven dates earlier, day-one views can already inform today's draft. The method also requires at least three readings on older posts. In research mode a posting-date count can contribute from yesterday. Keep the sampling convention consistent. Do not mix daily archive readings with exact-hour readings on an account. A checkpoint entered into the history must represent the value known then. The importer cannot reconstruct historical edits to a CSV.

`forecast`, `nowcast`, `backtest-drafts` and `backtest-nowcast` accept `--model local` (the default) and `--model research` (noncommercial research only). Look for `earlier_day_one` and `text_adjustment` in the creator information and `account_growth` with panel `account` for a fitted local update. A fitted draft's `creator_model.knots` are neutral 10th, 50th and 90th percentiles in log₁₀(views + 1). Read the output `quantiles` for the judged result. The day-one `panel` codes U3w, U4 and U9 mean views only, two readings, and views with engagement respectively. An unavailable observation is always distinct from a measured zero.

For automatic creator comparisons use one dated row per organic TikTok, seven-day `views`, duration in (0, 60] seconds and a default window of 10. Include the original caption and other creative fields where available. To index earlier media, name each file after its exact `video_id`, for example `clip01.mp4`. Run `analyze_video.py --index-dir videos --out D/analysis` on a single directory of MP4, MOV, M4V or WebM files. This replaces each matching `features.json` without transcription. A single clip can instead use `analyze_video.py clip01.mp4 --features-only --out D/analysis/clip01` with an optional `--transcript-file`. A duration and transcript supplied directly take precedence over indexed fields.

Add a pre-publication predictor score in a separate column such as `higgsfield_score`. Keep filenames, paths and captions free of performance clues. Use absolute local video paths for blind comparisons. Keep at least two older eligible results before the first video you want to score. Rebuilding the queue after the history or mapping changes archives old judgments separately.

For a valid import, follow these conventions.

- Map an unrecognised header with `--map views="Vues de la vidéo"`.
- Numbers may be written as `12500`, `12,500` or `12.5K`. Rates may be `0.31`, `31` or `31%`.
- Use ISO timestamps where possible. Timestamps with offsets are converted to UTC. With a recognized date column, rows are sorted by date. Dates that fit two formats (03/04/2026) trigger a warning; fix with `--date-format %m/%d/%Y`.
- Without a date column, rows are assumed newest first; pass `--order oldest-first` otherwise.
- Posts younger than 7 days are kept but left out of the baseline, because their numbers are still growing. Change with `--min-age-days`.
- Rows recorded with `resolve` survive a re-import unless the new file has the same `video_id`. If the new export contains those posts under other ids, re-import with `--drop-resolved`.

## 4. Targets

Pass one or several to `forecast --target`, comma-separated. Numeric estimates for a target need at least 3 settled posts with usable values. Positive ratios exclude zero values, so check the printed per-target sample size.

| Target | Meaning | Needs |
|---|---|---|
| `views` | view count at the horizon | views |
| `likes`, `comments`, `shares`, `saves` | counts at the horizon | that column |
| `share_rate` | shares / views | shares, views |
| `engagement_rate` | (likes + comments + shares + saves) / views | views and at least one of the four |
| `hook_rate` | share of viewers who stay past the opening, as the platform reports it | hook_rate |
| `completion_rate` | share of viewers who watch to the end | completion_rate |
| `avg_watch_pct` | average watch time / duration | avg_watch_s, duration_s |

Count targets get the "2x / 3x / 10x the baseline" questions. Rates and ratios get "beats the baseline" and "top quarter" only.

## 5. The data folder

```
virality-data/<account>-<platform>/
  history.csv          normalised history, including posts added by `resolve`
  profile.json         baselines and the spread of past results per target
  predictions.jsonl    every logged forecast and nowcast, with its outcome once resolved
  calibration.json     measured reliability (backtest, live) and the fitted stack, if any
  snapshots.csv        early metrics logged with `snapshot`
  library/<video_id>/card.json   judged videos: description, sub-scores, outcome
  judgments/           your judge files (a convention, not required)
  analysis/<video_id>/features.json   optional local measurements for matching
  analysis/<video_id>/        other analysis outputs and sheets
  blind/               backtest queue, key and blind judgments
```

By default `export` leaves out common media files. The archive can include transcripts, paths, captions and results. Keep it private. Restore it with `import` into an empty account folder.

## 6. View goals, edits and checkpoints

- Use `forecast --goal 10K` for the event `views_ge_10000`. Find its odds in `p`, model base rate in `base`, raw threshold in `thresholds.counts` and outcome after resolution in `actual.hits`. Use a positive whole number. Include `views` among the targets.
- With `--edits`, read the first judge's fixes and test each proposed score individually across the judges. The `edits` array is sorted by `delta_pp` (percentage points). The event is the view goal or `above_baseline`. Use repeated `--set` to model multiple changes together. Both modes are previews. Only the original forecast belongs in the scoring log.
- Use `snapshot --age-min 60 --views 1.4K` for a checkpoint. Supplying the same ID and age corrects the count and retains metrics left unspecified. Rerun `nowcast` after a correction. With five or more comparable posts, it inherits the original baseline and goal. Use `nowcast --goal 20K` to specify another goal for that update.
- Use `--growth-start day0` (default), `60` or `180` on both `backtest-nowcast` and `nowcast` to choose which reading to pair with day one. A posting-day count can be logged with `snapshot --age-min 1440 --views 8000 --views-day0 3500`. Use a separate snapshot per exact hourly checkpoint. `--growth-start off` disables the two-reading adjustment.
- Supply `resolve --posted-at YYYY-MM-DD` when the date is known. Missing creative fields are filled from the logged draft when available. Rebuild the profile from a corrected export if the posted version changed. A complete example CSV is available in [the repository](https://github.com/aliameryassine-bit/Ali-Yassine-Virality-Forecaster/blob/main/examples/creator_history.csv).
- When upgrading from 0.1, run `profile --data D` to refresh the distribution from existing history. Past recorded probabilities stay as issued. Re-resolving a legacy record uses the advertised raw multiple and the original stored baseline.
