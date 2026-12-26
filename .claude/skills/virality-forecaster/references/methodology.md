# Methodology

How `vforecast.py` turns a judgment into numbers, and what each step assumes. Read this when a user asks where a number comes from.

## Contents

1. Relative performance
2. The account's own distribution
3. From sub-scores to one signal
4. From signal to forecast
5. Reliability
6. Ranking variants
7. Nowcasting
8. Scoring and head-to-head tests
9. What simulation shows
10. Assumptions and limits

## 1. Relative performance

Raw counts mostly measure account size, so every outcome is expressed relative to the account's recent norm.

- Each value is put on a scale where "relative" means a difference: `log10(value + 1)` for counts, `log10(value)` for ratios such as shares per view, and the logit for rates between 0 and 1.
- Use the median on the transformed scale of up to ten earlier usable results. Require two earlier values. The first two valid posts establish history and have no relative performance score. Appending later posts cannot change earlier baselines. With an even window the inverse-transformed median can differ from an arithmetic median.
- For a new post, use the most recent settled history. Exclude dated posts younger than seven days by default. Rows recorded with `resolve` count as final. In a dated blind comparison, an earlier post must also have reached the chosen age at the time of the evaluated post. Where timestamps are missing, chronological file order is the only available check.
- Subtract the baseline on the transformed scale to obtain `rp`. Use the original count to settle events. If the baseline is 100, a result of 200 hits 2× exactly. The corresponding position on the transformed scale is `log10(201) - log10(101)`. Store this event's raw threshold at forecast time. Beating the baseline requires strictly more. Multiples and fixed goals include equality.
- Rates bounded by 0 and 1 retain zeros and ones, clipped slightly inward for the logit. The positive-ratio model requires nonzero values for share rate, engagement rate and average watch fraction. Avoid using it as a summary of all posts when zeros are common.

## 2. The account's own distribution

The distribution of past `rp` values gives the model base rates before considering the draft. These are smoothed estimates. A literal count of prior hits can differ.

- Sort the n historical differences and place the i-th value at i/(n+1). Interpolate between them on a normal quantile scale.
- Blend the empirical shape with a two-piece normal curve, allowing different spreads above and below the median. The empirical weight is n/(n+8). With fewer than three differences, center the smooth component at zero. Treat sparse histories as low confidence.
- Extrapolate past observed extremes with a normal tail on each side. Events beyond the observed history depend strongly on this assumption. Skip multiples when the baseline is zero.
- Without three usable results for a target, report at most a rough model percentile. Withhold account-specific odds and ranges for that target.

## 3. From sub-scores to one signal

- A sub-score maps to a bell-curve position through its percentile definition: 1, 2, 3, 4, 5, 6, 7 become -2.05, -1.28, -0.52, 0, +0.52, +1.28, +2.05, with straight lines in between.
- The composite for a target is a weighted mean of those positions:

| Target | stop_power | hold | share_save | comment_trigger | rewatch_loop | audience_fit |
|---|---|---|---|---|---|---|
| views, likes | .25 | .25 | .20 | .10 | .10 | .10 |
| shares | .15 | .15 | .50 | | .10 | .10 |
| comments | .15 | .15 | | .50 | | .20 |
| saves | | .20 | .60 | | | .20 |
| share_rate | | .15 | .70 | | | .15 |
| engagement_rate | | .20 | .30 | .30 | | .20 |
| hook_rate | .75 | | | | | .25 |
| completion_rate | .10 | .60 | | | .15 | .15 |
| avg_watch_pct | .10 | .60 | | | .20 | .10 |

  These weights are design choices, not fitted values. A backtest prints the rank correlation of each sub-score with real outcomes, which shows whether they suit a given account.
- A mean of several correlated scores varies less than a single score, so the composite is rescaled to unit spread assuming an average correlation of 0.5 between sub-scores.
- **Own scale.** Once the account's library holds 12 or more judged videos, the composite is instead converted to its percentile among those videos. This removes the judge's general leniency or harshness and compares the video with this account's usual output, which is what the baseline measures.
- **Anchors.** If the judge placed the video among past videos with known results, that percentile is converted to a bell-curve position and averaged with the composite.
- **Context.** The three context scores (each -2 to +2) are summed and scaled so that +2 on all three equals a top-10% tailwind. The result is added with a gain of 0.5 for views, likes, shares and comments, 0.25 for saves and the engagement ratios, and 0 for retention rates.
- **Several judges.** Sub-scores are averaged per dimension before anything else.
- The final signal `z` is limited to the range -2.5 to +2.5.

## 4. From signal to forecast

The signal and the outcome are modelled as jointly normal with correlation `r`, the judge's reliability, after both are put on a bell-curve scale. The starting distribution has mean `r * z` and variance `1 - r^2`. For eligible TikTok views the creator adjustment below shifts that mean.

- The chance of reaching a threshold is the upper tail beyond its position in the account's distribution. For a count goal G, transform it as `log10(G + 1) - baseline_latent`. For a multiple k, set G to k times the original baseline. The same thresholds drive the printed odds and outcome checks.
- The range comes from mapping the 10th, 25th, 50th, 75th and 90th percentiles of that distribution back through the account's quantile function.
- With `r = 0` the forecast equals the account's base rates exactly. With `r = 0.25`, a top-10% signal moves the expected result only from the 50th to about the 63rd percentile. This is regression to the mean, applied on purpose: a judgment gets exactly as much say as it has earned.
- A consequence worth knowing: when reliability is high, a mildly positive signal can lower the chance of an extreme hit below the base rate, because the forecast has become narrower around "somewhat above average".

For `--edits`, apply each proposed change separately to the original judgment and recompute the forecast with the same reliability and baseline. Sort by the change in percentage points on the view goal or, without a goal, on beating baseline. A proposed shift in a sub-score is subjective. Testing it on viewers is the way to measure its effect. Use `--set` for combined changes.

### Default draft model

The default local estimator targets seven-day views on dated organic TikToks with a ten-post baseline, a measured duration up to 60 seconds and a distinct draft ID. Use a single account and separate distribution type. When eligible, it estimates the three quantiles from the account’s observations. Preserve the earlier multimedia option when it has qualified on account replays. Scripts, storyboards, missing durations, a zero reliability estimate, active external blends and other platforms use their own fallback paths.

With 3–9 earlier settled posts use equal weights. With ten or more, consider up to 30. Halve the weight every twelve posts and multiply by `1 + 2 exp(−7d) + 6J + 3M`. Here `d` is the absolute difference in log₁₀(duration + 1), `J` the overlap of word sets divided by their union, and `M` is 0.6 for an identical known music ID or zero. The words come from the supplied caption, overlay and available transcript. Interpolate the 10th, 50th and 90th percentiles of earlier log views at the middle of each observation's cumulative weight.

Keep the median. Blend the lower and upper distances from the median toward 0.35 and 0.45 log units respectively. Give the observed distances weight `n / (n + 10)`. Widen both by 25% below ten observations. In live use, a dated row exactly on the settlement boundary can delay the account adjustment until the following calendar day. When fewer than three settled posts exist, omit account odds and numeric ranges.

### Recent uploads and text density

In the draft adjustment, use the median log₁₀(views + 1) of day-one readings on the account's uploads aged two to seven dates. Compare with the last ten such readings on posts at least eight dates old, requiring three older readings. Apply half the difference, clipped before halving to ±0.5 and multiplied by n / (n + 5), to all three quantiles. Here n counts recent qualifying uploads. Exclude current engagement and posts still awaiting the relevant reading. An earlier upload can contribute before its final views are known.

For local forecasts, measure unique words in the caption and overlay, excluding transcript. Use log₁₀((words + 1) / (seconds + 1)). Within the last 30 settled observations, regress deviations from median log views, capped at ±0.5, on this centered feature with a ridge penalty of 5. Require ten observations, five with text and text on the draft. Cap the shift at ±0.1. Use only the signals present. The effect can be positive or negative. A caption edit changes an input assumption, with no causal interpretation.

### Optional research fit

Choose `--model research` for noncommercial analysis. Three boosted tree ensembles estimate the 10th, 50th and 90th percentiles. The draft model uses up to 60 settled posts and predicts differences from the latest ten-post median. It sees history levels, spread, drift, post ages, duration, and past views associated with similar text or music. It uses no follower counts, account identity or engagement on the unpublished draft. This option is separate from the creator's own online reliability record.

When recent day-one pace qualifies, the research model averages the pace-adjusted draft quantiles with a second set of quantiles using summaries of earlier day-zero and day-one counts. Without qualifying pace data, use the primary research fit alone. The local methods never load these trees.

Both draft estimators use one normal curve with a different scale on each side of the median. Each scale equals its fitted side distance divided by the standard normal 90th percentile. A judgment moves the standardized location by `r × z`. The neutral fit already estimates a predictive interval, so do not narrow it a second time for the judge. Reuse the account's original thresholds and base rates. Any supplemental movement from a creative judgment, context or edit score is a modeling assumption. The held-out study measured the neutral case.

### Matched baseline and media comparisons

The matched baseline estimates a shift from comparable posts. The local model can select multimedia matches when they help in account replays. Use `--no-creator` to omit creator adjustments.

For a finished organic TikTok, estimate a local correction to the seven-day view forecast. Use a dated, settled history, a 10-post window and a distinct draft ID. The draft and the latest 10–30 usable posts need positive durations up to 60 seconds. Missing evidence, a zero reliability estimate, `--no-creator`, or a fitted external blend in use leaves the original estimate intact. The skill fits the following model using only this account.

1. For the last 30 log counts at most, subtract the median of the latest ten. Divide by the larger of 0.16 and 1.4826 times the median absolute deviation of the full group. Clip to ±2. Call these values `u`.
2. Measure similarity by adding up to 0.25 for nearby durations, Jaccard similarity of case-folded word sets from the caption, visible text and transcript, and 0.6 for an identical known music ID. The length term is `0.25 exp(−5 |log10((draft seconds + 1)/(prior seconds + 1))|)`.
3. For each post use `w = exp(6 × (similarity − maximum similarity))`. The fitted shift is `0.65 median(u) + 0.70 Σ[w × (u − mean(u))] / (Σw + 3)`, capped at ±0.85. The first term estimates drift between two history windows. The second shrinks sparse matches toward zero and vanishes for equal weights. The three IDs shown are examples from the fit.
4. Add the selected shift to `r * z` for the median, ranges and event probabilities. Keep base rates, thresholds and judge reliability unchanged. Hold this shift fixed in edit scenarios. Re-analyze an actual new cut.

The optional media model adds up to 0.45 per shared channel, using `0.45 exp(−7 × mean absolute feature distance)`. Visual measurements summarize opening and overall RGB layout on a 3×3 grid and motion at four samples per second. Audio measurements summarize energy in four bands, level, variability, onset and quiet time. These measurements cannot establish topic, emotion or a viewer's reaction.

`backtest-drafts` rebuilds the distribution and local fit for each eligible post. Only outcomes that settled strictly before publication enter the fit or select the method. Both sides use a neutral judgment. If the simpler adjustment fails to reduce absolute log error over the last 30 eligible replays, revert to the original estimate. Before 30 cases it is provisional. The media model needs measurements on the draft and at least 10 prior posts. It must beat both simpler options on at least 15 matched replays in the latest 30, comparing total absolute log error. The scoreboard separately compares the actual logged forecast with its stored unadjusted median on matched posts.

### Retention and repeated topics

When measured curves exist for at least five of the recent comparable posts with durations from 0.8 to 1.25 times the draft's duration, use up to ten nearest examples. Estimate a weighted mean at each second using the same examples throughout, stopping at the shortest available curve or the end of the draft. The largest estimated one-second decline is a prompt for inspection. No historical curves means no numerical retention estimate. This feature has no independent accuracy test.

Compare the latest ten posts with the preceding ten for shared music IDs or word-set overlap of at least 0.25. These account counts and the retention summary add no extra term to the view forecast. Check external evidence separately for platform trends.

## 5. Reliability

- Starting values are assumptions: 0.25 for counts and engagement ratios, 0.35 for retention measures (hook rate, completion rate, average watch share). They are deliberately modest. Trained models reach rank correlations around 0.6 to 0.7 on large datasets (see `evidence.md`), but those models learned from over a hundred thousand labelled videos and predict across creators. An untrained judge predicting how one creator's video deviates from that creator's own norm should be assumed much weaker until measured.
- The starting value counts as 20 observations. Measured rank correlations from blind backtests and from resolved live forecasts are averaged with it, weighted by sample size, on the Fisher scale: `r = tanh((20 * atanh(r0) + n_b * atanh(r_b) + n_l * atanh(r_l)) / (20 + n_b + n_l))`. A source needs at least 5 scored videos to count. The result is limited to 0 to 0.9.
- Judgments made from a script or storyboard are multiplied by 0.6, another assumption.
- Underestimating reliability costs sharpness but keeps the odds honest. Overestimating it produces confident forecasts that fail, which is the worse error, so every default leans low.

After `resolve`, recompute the live correlation for each affected target with at least five distinct scorable pre-publication forecasts. Keep the latest scored forecast per video. The signal used for reliability is the judgment before the creator shift. If the correlation becomes undefined, remove the live contribution. This affects future forecasts only.

## 6. Ranking variants

Pairwise judgments are fitted with a Bradley-Terry model (MM algorithm). A margin of 1, 2 or 3 counts as 0.62, 0.75 or 0.88 of a win, a tie as half. Each item also plays one drawn game against a phantom average item, which keeps strengths finite when an item wins everything. The judge's preference `p` for the top item over the runner-up becomes a model estimate `Phi(r * Phi^-1(p) / sqrt(1 - r^2))`: with the starting reliability of 0.25, a 68% preference becomes about 55% and even an 88% preference only 62%. The script calls 65% or more a clear pick, 55 to 64% a lean, and anything lower a toss-up. Using the reliability of single-video judgments for comparisons between variants is an assumption. Require both presentation orders for every pair. A flip can offset the first vote. The modeled chance has no independent A/B calibration.

## 7. Nowcasting

Early and final popularity are close to linearly related on a log scale, which is the basis of most post-publish prediction.

- From this account's past videos that have a snapshot at a similar age (within a factor of 1.6) and a final count, the script fits `log10(final + 1) = a + b * log10(early + 1)`.
- With fewer than 10 such videos the slope is fixed at 1 (a constant multiplier); with more it is estimated and shrunk toward 1.
- The regression gives a Student-t prediction interval. With few posts it can be wide.
- If a pre-post forecast exists for the video, the two estimates are combined by precision on the log scale. The early signal usually gets nearly all the weight.
- For a TikTok profile with a seven-day horizon and 10+ comparable posts, an update within a factor of 1.6 of 1,440 minutes also uses the growth of videos with similar starts. Pick the nearest half by distance in `log10(early + 1)`, keeping at least 20 when available and all ties at the boundary. With 10–20 posts, use all. Sort their log growth `log10((final + 1) / (early + 1))`. Interpolate at ranks `i/(n+1)` and hold the endpoints constant beyond observed ranks.
- At each percentile, combine 75% of the current log count plus that growth with 25% of the regression estimate on the same log scale, floored at the current count. Invert this same curve for target probabilities. The weight was selected on a separate development group. See [the evidence notes](evidence.md) for what was tested. Earlier updates and other platforms keep the regression.
- The forecast never goes below the views already counted. Reuse the pre-post baseline and view goal when available. A corrected snapshot replaces the same age for the same video. Recomputing a checkpoint replaces its open estimate.
- Report interval coverage by age and show the number of unique posts. Multiple checkpoints of one video share a final count and are dependent.

### Two readings for a day-one update

At 1,440 minutes on the seven-day TikTok profile, pair a posting-date observation with the day-one count. Alternatively choose an exact 60- or 180-minute first observation with `--growth-start`. Require the same pair on the current video and at least ten past posts. Skip missing or decreasing pairs. Without enough pairs, or with `--growth-start off`, keep the update above.

For up to 120 recent matched posts, compare log day-one views and log growth between readings with weights 2 and 3. Optionally compare log ratios for likes, shares plus saves, and comments with weights 0.6, 0.35 and 0.15. Use base-10 logs with one added to each count. Require complete data for each included channel across the matched set. Use the nearest `floor(n^0.6)` examples by weighted absolute distance, constrained to 5–20 plus ties.

Let `P(q)` be the original day-one log forecast at quantile q and `N(q)` the log of current views plus one, increased by the matched day-one to final log growth quantile. The new estimate is `0.5 × (P(q) + N(q)) + 0.2 × (N(0.5) − P(0.5))`, floored at the current log count. This moves the median 70% of the way to the neighbor median and averages the two spreads. Use the same curve for probabilities. Only the posting-date and day-one combination has a large public test, with calendar observations.

### Account engagement adjustment

Use the account baseline for updates with an active draft prior, an alternate growth start, fewer than ten paired results or incomplete engagement evidence. Otherwise use up to 60 own paired posts. Require likes, shares, comments and saves at day one and five complete prior sets. Inputs are log ratios with one added to counts and, if available, the log of the day-zero to day-one log increment plus 0.03. Within this account, center and scale each predictor, cap at two standard deviations and use zero for an unknown centered value. Regress the bounded deviation of log growth around its median on these signals with a ridge penalty of 20. Growth here is the natural log of the nonnegative day-one to day-seven log₁₀ increment plus 0.02. Shift the median by half the fitted change capped before halving at ±0.7. Multiply both side distances by 0.975 with a 0.02 floor. Invert this transform with a floor at observed plays. No pooled parameters enter this update. Research updates use the separate numerical fit described below.

### Optional day-one research update

For a 1,440-minute snapshot on a dated seven-day TikTok profile, `--model research` estimates growth from up to 60 earlier exact pairs. Require at least five. Use the views-only fit when detailed inputs are missing. If the posting-date observation and five earlier pairs exist, use the two-count fit. If all four current engagement counts and at least five complete earlier engagement rows are available, use the richer fit. The latter can handle missing posting-date counts. Choose the usual update for other ages, paid histories, other platforms, unavailable histories or explicitly selected hourly starts.

Write `x = log₁₀(day-one views + 1)`. The trees estimate quantiles of `ln(max(0, log₁₀(day-seven views + 1) − x) + 0.02)`. They use log levels, past growth dispersion, rank among prior starts and available early ratios. Expand the two fitted distances by 5% on that scale. Sort crossing estimates and keep a minimum side distance of 0.02. Apply the same two-sided curve for all probabilities and intervals. Exponentiate each quantile, subtract 0.02 and floor the increment at zero before adding it to x. The model omits the prior judgment. Goals already reached have probability one. Missing observations never substitute for a zero count.

### Historical replay

`backtest-nowcast` requires dated final counts and a positive horizon, configured via `profile --min-age-days`. Each test case needs the exact requested age and five or more comparable earlier posts. Use only results whose horizon ended strictly before that checkpoint. Use the nearest eligible checkpoint at a similar age for each training post. Exclude training counts that fall between early and final. Retain such cases when evaluating to avoid selecting outcomes. Replays use early measurements alone, omitting any pre-publication forecast and calibration. This assumes historical counts really were observed at the stated ages. A file of current lifetime totals cannot establish seven-day accuracy.

Score the median by mean absolute error in `log10(views + 1)`. The 80% interval score on the same scale is `upper − lower + 10 × max(0, lower − actual, actual − upper)`. This penalizes both excessive width and misses. Lower is better for both errors. Coverage measures how often the interval contains the outcome.

## 8. Scoring and head-to-head tests

- **Ranking skill**: Spearman rank correlation between the signal and realised relative performance, with a 95% bootstrap interval (2000 resamples), and pairwise accuracy (how often the higher-rated of two videos did better).
- **Calibration**: Brier score of each probability against what happened, compared with the Brier score of always quoting the base rate. Brier skill above 0 means the forecast had lower squared error on this sample. Score even if every observation has the same outcome. Omit relative skill when the base-rate error is zero. Different absolute goals are separate events.
- **Coverage**: how often the 80% range contained the outcome. Far below 80% means overconfidence.
- **Head-to-head**: use the intersection with another predictor's scores. Report the observed difference of Spearman correlations on this subset with a paired bootstrap interval. If the interval spans zero, report no clear winner. A constant signal has no defined correlation. Exclude posts already logged for live evaluation of that target. The usual bootstrap assumes exchangeability and can understate uncertainty for serially related posts.
- **Stacking**: with 30 or more videos, a ridge regression on the normal scores of the judge signal and the external scores predicts the normal score of the outcome. Recompute all ranks using only the training rows in each leave-one-out fold. Score the held-out predictors against those rows. Estimate reliability by shrinking the resulting rank correlation toward the prior. Compare it with the judge alone on the matched rows before supplying external scores. Leave-one-out can train on later videos. Use subsequent live results for a prospective check.

## 9. What simulation shows

Run `python tests/calibration_sim.py` to reproduce this table. Each row represents 400 simulated accounts, ten successive forecasts per account and a simulated signal with a true correlation of 0.5 with latent quality. Estimate its reliability on the initial history only. At each step, use only results before the current post for the baseline and distribution.

| Tail shape | Posts of history | 80% range held | P(2x): forecast / observed | P(3x): forecast / observed | P(10x): forecast / observed | Brier skill, 2x |
|---|---|---|---|---|---|---|
| normal | 8 | 81.1% | 23.8% / 20.9% | 13.9% / 10.4% | 1.9% / 0.5% | +0.10 |
| normal | 30 | 80.9% | 21.8% / 21.8% | 11.5% / 10.8% | 1.2% / 0.4% | +0.13 |
| normal | 80 | 82.8% | 21.5% / 21.9% | 10.8% / 9.6% | 0.9% / 0.4% | +0.12 |
| skewed | 8 | 82.0% | 24.9% / 22.6% | 15.8% / 13.4% | 3.4% / 2.1% | +0.10 |
| skewed | 30 | 81.9% | 23.6% / 23.8% | 14.1% / 14.0% | 2.9% / 2.0% | +0.13 |
| skewed | 80 | 83.0% | 23.5% / 23.9% | 13.7% / 13.2% | 2.5% / 1.9% | +0.13 |
| occasional breakouts | 8 | 81.3% | 21.0% / 16.2% | 12.1% / 7.9% | 3.5% / 2.9% | +0.09 |
| occasional breakouts | 30 | 80.8% | 17.6% / 17.2% | 9.6% / 8.6% | 3.4% / 3.0% | +0.12 |
| occasional breakouts | 80 | 83.2% | 17.0% / 16.8% | 8.7% / 7.7% | 3.3% / 2.6% | +0.11 |

Across these settings, 80% intervals covered 80.8% to 83.2% of results. With eight initial posts, 2× odds ran up to 4.8 percentage points high. In the normal setting with 30 initial posts, the model estimated 10× at 1.2% while 0.4% reached it. Very rare events need particular caution. In the separate zero-signal check with 30 posts, Brier skill for 2× rounded to 0.000.

This checks the numerical model on simulated data. It cannot measure a judge's ability to read a real video.

## 10. Assumptions and limits

- **One reliability number per target.** The model assumes the judge is equally good at spotting flops and hits. If it is better at one, the tails will be off even when the overall ranking is good.
- **Weights and starting values are assumptions** until a backtest replaces or checks them.
- **The baseline lags.** A median of the last 10 posts reacts slowly to a step change, for example the follower jump after a breakout.
- **Platforms change.** A history from before a large change in a platform's distribution describes a different world.
- **One horizon.** Late bloomers that take off after the horizon are scored as what they were at the horizon.
- **Small samples.** With 20 scored videos a rank correlation of 0.4 has an interval of roughly 0 to 0.7. Report the interval.
- **Perception.** The judge sees frames, a transcript and audio statistics. It does not hear the sound, see the competing feed, or know the platform's current distribution rules.
- **Backtest contamination.** If the judge has seen a video's results, or the video itself is well known, the backtest overstates reliability. Use the account's own videos and judge them blind.
