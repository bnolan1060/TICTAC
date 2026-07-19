# Utility Legislation Sweep

Weekly sweep of [Open States](https://openstates.org) for state-level
legislation related to utilities (electric, gas, water, ratepayer/rate-case,
utility commissions, net metering, disconnection policy, etc). Produces an
HTML report of anything **new or changed** since the last run.

Coverage is state legislatures only — Open States does not include federal
(Congress) bills. Add the Congress.gov API alongside this later if federal
coverage is needed.

## One-time setup

1. Create a free Open States account and generate an API key:
   - Register at <https://openstates.org>
   - Generate a key at <https://open.pluralpolicy.com>
2. In this repo, go to **Settings → Secrets and variables → Actions** and add
   a repository secret named `OPENSTATES_API_KEY` with that key.
3. That's it — `.github/workflows/utility-sweep.yml` runs automatically every
   Monday. You can also trigger it manually from the **Actions** tab
   ("Run workflow").

## What it does

`sweep.py`:

1. Searches Open States' `/bills` endpoint across all states for a curated
   list of utility-related keywords (see `KEYWORDS` in `sweep.py`).
2. Compares results against `seen_bills.json`, the record of bills seen in
   previous runs.
3. Writes an HTML report to `reports/<date>.html` (and `reports/latest.html`)
   listing anything new, or whose latest action changed since last time.
4. Updates and commits `seen_bills.json` so the next run only reports deltas.

The **first run** will report every matching bill currently open, since
there's no prior state yet — that's expected; it's establishing the
baseline. Every run after that only shows what's new or changed.

## Tuning

- `KEYWORDS` — add/remove search terms in `sweep.py`.
- `MAX_PAGES_PER_KEYWORD` / `PER_PAGE` — how many results to pull per term
  per run (defaults are conservative to stay well within Open States' free
  API quota).
- Cron schedule — edit the `cron:` line in
  `.github/workflows/utility-sweep.yml`.

## Running locally

```bash
pip install -r requirements.txt
export OPENSTATES_API_KEY=your_key_here
python sweep.py
```
