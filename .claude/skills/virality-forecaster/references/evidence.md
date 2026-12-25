# Forecast evidence

Use these results to explain the scope and uncertainty of a forecast. Distinguish account-specific measurements from this public evaluation and from other published studies.

## Seven-day TikTok evaluation

The study used unflagged TikTok videos up to 60 seconds long, published February 1 through March 13, 2025. It held the draft judgment neutral and used daily observations. Calendar dates do not establish exact hours. Some outcomes appeared in other analyses of the same public panel. Treat the results as exploratory.

| Model | Posts / creators | Mean absolute log error | 80% interval coverage |
|---|---:|---:|---:|
| Local draft | 27,743 / 1,509 | 0.24463 | 79.70% |
| Local day-one update | 27,600 / 1,476 | 0.05974 | 82.33% |
| Research draft | 27,743 / 1,509 | 0.24113 | 80.48% |
| Research day-one update | 27,600 / 1,476 | 0.05588 | 80.59% |

Errors are measured in log₁₀(views + 1). The simple median of the ten most recent settled posts scored 0.25883. The local draft estimate ranked different posts correctly in 54.17% of 36,183 same-creator, same-day pairs with half credit for ties. This cannot tell us whether an edit will improve a given video.

- **Calibration.** The average local estimate for doubling the account baseline was 16.45%. The observed frequency was 14.71%. Explain that the model can overstate breakout odds.
- **Sparse history.** With only five measured pairs visible, the research update's 80% interval covered 76.35% of outcomes. Avoid precise odds when observations are scarce. With few settled posts, describe the evidence and its limits.
- **Account size.** Local draft coverage was 74.79% on accounts with at least 100,000 followers. Show the range and check account-specific results when available.
- **Scope.** These figures do not establish performance for other platforms, boosted distribution, exact-hour counts or creative judgments. [Read the study and uncertainty estimates](https://github.com/aliameryassine-bit/Ali-Yassine-Virality-Forecaster/tree/main/benchmarks/investigation).

### Research model provenance

The optional `scripts/research_trees.json` contains numerical splits and leaf values from quantile regressions fitted to aggregate signals. Use this fit for noncommercial research. Derived from lingbow's [TikTok Creator and Video Engagement (1M)](https://huggingface.co/datasets/lingbow/tiktok-video-engagement-1m/tree/44d4b684f2d213941dae5928fc111cf4ab6cd257), excluding the authors in the [200K panel](https://huggingface.co/datasets/lingbow/tiktok-video-engagement-200k/tree/ef0da889e05dea58754bc0ce2d0e2ed6b697fdf2), supplied under [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/). The transformation used earlier observed counts and numerical summaries of content and history. No source footage, text, account IDs or individual rows are bundled. The studies cite Zhang, W., Xie, Y., and Wang, L. (2026), [When Does Trend-Following Pay Off? Evidence from Trending Content and Hashtag Use](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=7371418). The default local model runs without this fit.

## Contents

1. Key findings
2. A large part of the outcome is not in the content
3. What can be predicted before posting
4. What early numbers add
5. What makes people share
6. Predicted brain response as a virality signal
7. Forecasting practice
8. How each finding shaped this skill
9. References

## 1. Key findings

- Identical content can perform differently across audiences and dates. Start with the account's own distribution.
- Studies of retention, sharing and reach each measure different outcomes. Keep those targets separate.
- Early observations help update a forecast after posting. Exclude them from the prediction for the same draft.
- Compare tools with blind, paired forecasts on the same posts. Correlations from unrelated datasets do not establish which tool works best for this creator.

## 2. A large part of the outcome is not in the content

**Identical songs, different worlds.** Salganik, Dodds and Watts (2006) ran an online music market with 14,341 participants split into parallel "worlds". When people could see what others had downloaded, success became both more unequal and less predictable. Quality mattered only partly: the best songs seldom did poorly and the worst seldom did well, but anything else was possible.

**Identical photos, different cascades.** Cheng and colleagues (2014) studied Facebook photo reshares and found 983 groups of identical photos uploaded many times. The uploads of one photo reached very different sizes, and which upload became the largest was better predicted by how fast it spread early than by anything else.

**A ceiling even with rich data.** Martin and colleagues (2016) predicted cascade sizes on Twitter using extensive data on users, content and past performance. Their best models explained under half of the variance, and they argue that performance would stay bounded well below certainty even with unlimited data.

## 3. What can be predicted before posting

**Retention, from the video itself.** On SnapUGC (about 120,000 Snapchat Spotlight videos, of which 106,192 for training), the target is the share of viewers who keep watching past five seconds. Sun and colleagues (2025) fine-tuned large multimodal models on it. A model given frames, text and the audio track reached a rank correlation of 0.691 on the test set, one given frames and text reached 0.665, and their ensemble won the VQualA 2025 challenge with a rank correlation of 0.707. The authors credit audio for the gap, though they did not isolate it with an ablation.

**Popular or not.** Kayal and colleagues (2025) had a language model judge videos from text descriptions of their frames plus titles and captions, without fine-tuning. On 13,639 popular videos it reached 82% accuracy, against 80% for a supervised network on content embeddings, and 85.5% when the two were combined. All the videos were already popular, so this is an easier setting than a random draft.

**Views after a week, with web context.** Heo and Lee (2026) built WebShorts, 14,000 YouTube Shorts tracked for seven days, each with a card of open-web context (the topic and entities, public discourse, activity around related content). Their best offline model reached a rank correlation of 0.612 with day-7 views, and 0.677 when it kept adapting online as the results of earlier videos came in. In a like-for-like comparison, adding the web-context card to a content-only model raised the rank correlation from 0.448 to 0.518. The scope is English-language YouTube Shorts.

The studies use different targets and large datasets. Across creators, some predictive information comes from who posted the video. Estimating how a draft will compare with a single creator's usual performance is a separate task. Rank correlation alone does not determine the fraction of correct pairwise choices.

## 4. What early numbers add

Szabo and Huberman (2010) showed that on Digg, access counts from the first two hours forecast popularity thirty days later, and that on YouTube ten days of data gave the same performance, because early and later popularity are strongly correlated after a log transformation.

Cheng and colleagues (2014) predicted whether a cascade would double in size. After only the first five reshares, accuracy was 0.795 against a 0.5 chance level, and it rose as more reshares were observed. Timing features alone came within 0.025 of the full model, content features were weak predictors, and the sentiment of the caption text performed at chance.

These findings motivate a separate update when early observations are available.

## 5. What makes people share

Berger and Milkman (2012) analysed three months of New York Times articles. Positive content was shared more than negative, and beyond valence, content evoking high-arousal emotions (awe, anger, anxiety) was shared more while low-arousal sadness was shared less. The effects held after controlling for how surprising, interesting or useful the content was, and experiments supported a causal reading.

Tellis and colleagues (2019) studied sharing of YouTube video ads across two field studies with 11 emotion measures and over 60 ad characteristics. Information-focused content reduced sharing except for risky purchases such as new or expensive products. Amusement, excitement, inspiration and warmth increased it. Drama, plot, surprise and characters helped by evoking those emotions. Prominent brand placement, especially early or lengthy, reduced sharing.

These findings inform the `share_save` dimension. They describe averages over many items and say little about any single video.

## 6. Predicted brain response as a virality signal

Some tools describe their score as the response of a modelled audience's brain. Higgsfield's Virality Predictor page (read on 14 November 2026) says it takes a clip of up to 15 seconds and returns a virality score, a peak hook timestamp, a hold rate, an engagement score and a heatmap of activated brain regions. The page gives no accuracy figures, benchmarks or validation studies, and does not describe the model or its training data.

The closest public evidence concerns a different, openly released model. Sahu and Pandey (2026) took TRIBE, the winning brain-encoding model of the 2025 Algonauts challenge, and tested whether its predicted global brain signal tracks behaviour on 48 YouTube videos. Within videos, the signal did not predict the "most replayed" heatmap (position-controlled partial correlation +0.058, 95% interval -0.04 to 0.15, not significant, with a Bayes factor of 3.2 in favour of no effect). Across videos, its rank correlation with views was -0.09 and with likes -0.14, neither significant. The authors list the limits: a modest sample of 48 videos that were all already popular, a biased behavioural target, a 60-second analysis window, and a cortical model that leaves out subcortical reward regions.

What can fairly be said: this is one small study of one open model, not a test of any commercial product, and absence of evidence in 48 videos is not proof of absence. But there is currently no public evidence that such a score predicts performance. The way to settle it for a given account is a head-to-head backtest, which `vforecast.py backtest-score --compare` runs.

## 7. Forecasting practice

Three findings inform the forecast design.

- **Start from the base rate.** Judging a case on its own features and ignoring how often such cases succeed is a known source of overconfidence. The account's own history is the reference class here.
- **Average independent judgments.** Schoenegger and colleagues (2024) found that the aggregated forecasts of 12 language models on 31 binary questions were statistically indistinguishable from a crowd of 925 human forecasters. Hence the option of several independent judges.
- **Score with proper scoring rules.** The Brier score rewards honest probabilities and penalises confident misses, which is why the scoreboard uses it and compares it with the base rate.

## 8. How each finding shaped this skill

| Finding | Design decision |
|---|---|
| Outcomes are partly luck, even for identical content | Output is odds and a range, with estimates pulled toward the base rate |
| Creator history carries much of the predictable signal | Everything is measured against the account's own rolling baseline |
| A score from an unmeasured judge has uncertain reliability | Reliability starts low (0.25 to 0.35) and is replaced by measurement |
| Audio and text matter alongside frames | The analysis extracts a transcript and audio statistics, and what could not be heard is declared a blind spot |
| Open-web context adds signal for view counts beyond the content itself | An explicit, evidence-backed context check with three scores |
| Early spread predicts final size far better than content | Snapshot and nowcast, with the pre-post forecast as a prior |
| Emotion, usefulness and brand placement can affect sharing | The `share_save` dimension of the rubric |
| Brain-response scores are unvalidated in public | A built-in head-to-head test, and stacking if the other score proves useful |
| Aggregated model forecasts can match a human crowd | Optional independent judges, averaged |

## 9. References

- Berger, J., & Milkman, K. L. (2012). What makes online content viral? *Journal of Marketing Research*, 49(2), 192-205. https://doi.org/10.1509/jmr.10.0353
- Cheng, J., Adamic, L. A., Dow, P. A., Kleinberg, J., & Leskovec, J. (2014). Can cascades be predicted? *WWW 2014*. https://arxiv.org/abs/1403.4608
- Heo, R., & Lee, D. (2026). Will it go viral? Grounding micro-video popularity prediction on the open web. https://arxiv.org/abs/2605.18653
- Higgsfield. Virality Predictor product page. https://higgsfield.ai/apps/virality-predictor (read 14 November 2026)
- Kayal, P., Mettes, P., Dehmamy, N., & Park, M. (2025). Large language models are natural video popularity predictors. *Findings of ACL 2025*, 11432-11464. https://aclanthology.org/2025.findings-acl.597
- Martin, T., Hofman, J. M., Sharma, A., Anderson, A., & Watts, D. J. (2016). Exploring limits to prediction in complex social systems. *WWW 2016*. https://arxiv.org/abs/1602.01013
- Sahu, B., & Pandey, S. (2026). A global predicted-fMRI drive signal from TRIBE does not predict YouTube replay heatmaps. https://arxiv.org/abs/2607.01400
- Salganik, M. J., Dodds, P. S., & Watts, D. J. (2006). Experimental study of inequality and unpredictability in an artificial cultural market. *Science*, 311(5762), 854-856. https://doi.org/10.1126/science.1121066
- Schoenegger, P., Tuminauskaite, I., Park, P. S., & Tetlock, P. E. (2024). Wisdom of the silicon crowd: LLM ensemble prediction capabilities rival human crowd accuracy. https://arxiv.org/abs/2402.19379
- Sun, W., Cao, L., Cao, Y., Zhang, W., Wen, W., Zhang, K., Chen, Z., Lu, F., Min, X., & Zhai, G. (2025). Engagement prediction of short videos with large multimodal models. https://arxiv.org/abs/2508.02516
- Szabo, G., & Huberman, B. A. (2010). Predicting the popularity of online content. *Communications of the ACM*, 53(8), 80-88. https://arxiv.org/abs/0811.0405
- Tellis, G. J., MacInnis, D. J., Tirunillai, S., & Zhang, Y. (2019). What drives virality (sharing) of online digital content? The critical role of information, emotion, and brand prominence. *Journal of Marketing*, 83(4), 1-20. https://doi.org/10.1177/0022242919841034
