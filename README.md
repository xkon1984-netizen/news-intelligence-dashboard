# News Intelligence Dashboard

A lightweight news monitoring dashboard for three editorial modes:

- Geopolitico
- Pontos Voice
- Sportdog

## MVP scope

The system discovers stories from configured RSS feeds, scores them with deterministic keyword rules, stores only the original article metadata and link, and displays the results in a static dashboard.

It does not rewrite articles and does not use AI APIs.

## Structure

- `config/sources.yaml` — monitored feeds and source weights
- `config/keywords.yaml` — scoring keywords per mode
- `config/modes.yaml` — mode thresholds
- `scripts/collect.py` — RSS collector and scorer
- `data/news.json` — generated feed consumed by the dashboard
- `dashboard/` — static dashboard
- `.github/workflows/news-monitor.yml` — scheduled collector
- `.github/workflows/deploy-pages.yml` — dashboard deployment

## Update cadence

The collector runs eight times a day at minute 23 past every third hour (UTC), and it can be started by hand with `workflow_dispatch`. A 15-minute cron was delayed and dropped by GitHub Actions often enough that `data/news.json` only moved about once a day. The schedule stays on the free GitHub-hosted runner.

## Full text

Google News RSS links of the form `/rss/articles/CBMi…` wrap a signed token and do not contain the publisher URL. Resolving them needs Google's signed redirect call, which is not stable from GitHub Actions, so those items stay on the summary (`Διαθέσιμη μόνο περίληψη`). Direct outlet RSS feeds use the article URL, and the collector reads that public page when it can.

## Next steps

1. Validate each starter feed.
2. Expand source lists for all three editorial modes.
3. Tune keyword scores and thresholds from real results.
4. Add stronger duplicate detection and source-language metadata.
