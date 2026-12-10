# Bot Detection: Traffic Analytics

Detection pipelines for platform abuse — fake-account waves, large-scale
scraping, and metric inflation (downloads/likes) — built the way a
Trust & Safety data engineer would build them: feature extraction from
traffic, account and behavioural data; robust anomaly scoring;
graph-based clustering of coordinated activity; a supervised classifier
calibrated on the precision/recall trade-off; and a feedback loop with
per-segment evaluation, false-positive monitoring and a dashboard.

Built as a portfolio project for a Senior Software/Data Engineer, Bot
Detection application (detection pipelines on large-scale traffic and
activity data, anomaly detection, clustering of coordinated activity,
graph-based approaches, supervised classifiers, dashboards, alerting).

## What it does

1. **Feature extraction** (`botdetect/features.py`) — per-account
   features from requests, sessions, endpoints, error rate, user-agent
   and IP diversity, account age, download/like velocity, night share
   and API share; plus the identity signals (IP subnet, user-agent,
   creation day) used for clustering.
2. **Anomaly scoring** (`botdetect/anomaly.py`) — median/MAD robust
   z-scores per feature, so a bot wave cannot drag the baseline the way
   a mean/std baseline would; combined score is the mean of the
   strongest few z-scores, with top contributors listed per account.
3. **Coordinated-activity clustering** (`botdetect/clustering.py`) —
   graph-based: two accounts link only when they share BOTH an IP
   subnet AND an identical user-agent AND were created within 7 days.
   Requiring the pair matters — a shared user-agent alone chains the
   whole population into one component, and a shared subnet alone can
   just be NAT. Connected components (union-find) are the candidate
   waves; a cluster is flagged when it is large and bot-like on average.
4. **Supervised classifier** (`botdetect/classifier.py`) — logistic
   regression written from scratch (stdlib only): standardisation,
   batch gradient descent, and a decision threshold calibrated by
   maximising F1 on the training split.
5. **Evaluation** (`botdetect/evaluation.py`) — confusion matrix,
   precision/recall/F1, ROC-AUC, false-positive rate, per-segment
   slices (a win on scrapers must not hide a failure on fake accounts),
   and a threshold sweep table.
6. **Pipeline** (`botdetect/pipeline.py`) — seeded synthetic data
   (500 accounts: humans, scrapers, fake-account waves,
   metric-inflation bots, and legitimate automation such as CI and
   research crawlers — the false-positive trap), train/test split,
   full detection flow, SQLite store for dashboard queries, JSON
   report and plain-text dashboard summary.

## How to run

```bash
pip install -r requirements.txt   # pytest only
python -m pytest -q               # 67 tests
python run_detection.py           # writes detection_report.json + detection_results.db + dashboard_summary.txt
python run_text_abuse.py          # prints the text-abuse classifier report as JSON
```

## Results from a real run

Seeded synthetic dataset, 500 accounts (300 train / 200 test).
Operating threshold 0.926, calibrated by F1 on the training split:

| Metric (test set) | Value |
|---|---|
| Precision | 1.000 |
| Recall | 0.959 |
| F1 | 0.979 |
| ROC-AUC | 1.000 |
| False-positive rate | 0.000 |
| Confusion matrix | TP=70, FP=0, TN=127, FN=3 |

Per-segment F1: scraper 1.000, metric inflation 0.973, fake account
0.957. Legitimate automation wrongly flagged: 0 of 25 — velocity
alone does not condemn CI and research crawlers. Coordinated
clusters: 26 found, 22 flagged (sizes 3–12, mean anomaly 2.8–4.6).

Threshold sweep (test set): at t=0.2 recall reaches 1.000 but one
legitimate account is flagged (precision 0.986, FPR 0.008); at
t=0.3–0.8 precision stays 1.000 with recall 1.000 on the sweep grid —
the operating point is a judgement call about how much review burden
each extra caught bot is worth, not a number the sweep picks alone.

## Added for the Notion Software Engineer, Trust & Safety role (Dec 3, 2026)

The same Trust & Safety question, aimed at AI workflows instead of web
traffic: which AI sessions are legitimate member use, and which are token
fraud, prompt-probing, or automated agent abuse?

7. **AI-agent-workflow abuse detection** (`botdetect/ai_misuse.py`) —
   600 seeded synthetic AI sessions across four segments (legitimate
   users, token fraud, prompt probes, agent abuse). A transparent
   weighted risk score from four signals — token burn (log tokens/hour),
   error/refusal rate, request burst rate, prompt repetition — evaluated
   with the same evaluation module as the bot pipeline. Seeded run at
   threshold 0.35: precision 1.000, recall 0.996, F1 0.998, ROC-AUC
   1.000, false-positive rate 0.000. Mean risk by segment: legitimate
   users 0.089, token fraud 0.553, prompt probes 0.676, agent abuse
   0.776. Token fraud burns >10x the tokens/hour of a legitimate user.
   All session data is synthetic and seeded; nothing here is real
   Notion user data.

## Added for the Zoom Machine Learning Engineer, Trust & Safety role (Dec 5, 2026)

The same Trust & Safety question, aimed at the message stream of a
communications platform: which meeting/chat messages are legitimate
discussion, and which are spam, harassment, or phishing?

8. **Text-message abuse classification** (`botdetect/text_abuse.py`) —
   800 seeded synthetic messages across four segments (legit, spam,
   harassment, phishing). Ten transparent token features — caps share,
   link count, exclamation count, repeated-character runs, log word
   count, unique-word ratio, digit share, mentions, urgency-word count,
   insult-word count — feed the same from-scratch logistic classifier
   as the bot pipeline, with the operating threshold calibrated by F1
   on the training split (480 train / 320 test). Seeded run at
   threshold 0.91: precision 1.000, recall 1.000, F1 1.000, ROC-AUC
   1.000, false-positive rate 0.000, per-segment recall 1.000 for spam,
   harassment and phishing. The classes are disjoint by construction
   (template messages), so the 1.000 checks the pipeline end to end —
   it is not a claim about real-world accuracy, where abusive language
   is far messier and adversarial. The insult word list is deliberately
   mild and stands in for the shape of abusive language, not its range.

## Added for the Salesforce Data Scientist MTS, Trust Intelligence role (Dec 10, 2026)

The same detection question, aimed at the SOC queue instead of the
model: which alerts deserve an analyst's time, and which are noise?

9. **SOC alert triage** (`botdetect/alert_triage.py`) — raw detection
   alerts become a ranked review queue: alerts below a risk threshold
   are suppressed as low-value, repeat alerts for the same account and
   signature inside a 24-hour dedupe window collapse to the
   highest-scoring one, and each queued alert keeps its top
   contributing signals so an analyst sees why it fired. The result
   reports queued / suppressed / deduped counts and the overall
   noise-reduction rate, so alert-volume reduction is measured, not
   asserted. 8 new tests; 67 pytest tests pass across the full suite.
   All alerts are synthetic; nothing here describes a real SOC.

## Honest limits

- **All data is synthetic and seeded.** No real platform, users,
  traffic, or abuse campaigns are involved, and nothing here is a
  claim about any employer's systems or about the author's work
  history; it is a self-contained demo built from scratch.
- **The classes are separable by design.** Precision 1.000 on a
  synthetic test set says the generator's bot behaviour is distinct
  from its human behaviour — on real traffic the same pipeline would
  face adaptive attackers, spoofed signals and far messier overlap.
  The 3 missed bots (all fake accounts with near-human behaviour) are
  the realistic part: the hardest bots are the ones that look human.
- **The classifier is a from-scratch logistic regression**, not a
  production model: no streaming detection, no online learning, no
  adversarial-robustness measurement of individual features as
  attackers adapt — those are the next steps, not claims made here.
- **Clustering is deliberately narrow**: subnet + user-agent +
  creation window. Real coordinated activity also hides behind
  residential proxies, rotating clients and staggered creation, which
  this rule would miss.
- **Evaluation is on a held-out split of the same synthetic
  distribution**, not on live traffic with delayed labels.

## Project layout

```
botdetect/
  features.py     per-account feature extraction + identity signals
  anomaly.py      median/MAD robust z-scores, combined score
  clustering.py   union-find coordinated-activity clusters
  classifier.py   from-scratch logistic regression + F1 threshold calibration
  evaluation.py   confusion matrix / P-R / F1 / ROC-AUC / segments / sweep
  ai_misuse.py    AI-workflow abuse risk score + evaluation (Notion addition)
  text_abuse.py   text-message abuse classification, 10 token features (Zoom addition)
  pipeline.py     seeded synthetic data + end-to-end run + dashboard text
run_detection.py  CLI entry point
run_text_abuse.py text-abuse classifier report as JSON
tests/            59 pytest tests
```
