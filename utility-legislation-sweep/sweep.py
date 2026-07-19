#!/usr/bin/env python3
"""Sweep Open States (https://v3.openstates.org) for state legislation
related to utilities, and report anything new or changed since the last run.

Requires the OPENSTATES_API_KEY environment variable. Register a free key at
https://openstates.org (account) then https://open.pluralpolicy.com (API key).
"""
import html
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

API_ROOT = "https://v3.openstates.org"
API_KEY = os.environ.get("OPENSTATES_API_KEY")

# Broad, overlapping search terms rather than relying on each state's own
# (inconsistent) subject taxonomy. Results are merged and de-duplicated by
# bill id, so overlap between terms just costs an extra request, not an
# extra report entry.
KEYWORDS = [
    "public utility",
    "public utilities",
    "electric utility",
    "gas utility",
    "water utility",
    "utility rate",
    "ratepayer",
    "utility commission",
    "net metering",
    "utility disconnection",
    "investor-owned utility",
    "municipal utility",
]

PER_PAGE = 20
MAX_PAGES_PER_KEYWORD = 3
REQUEST_DELAY_SECONDS = 1.0

ROOT = Path(__file__).parent
STATE_FILE = ROOT / "seen_bills.json"
REPORTS_DIR = ROOT / "reports"


def fetch_bills_for_keyword(session, keyword):
    """Return {bill_id: bill} for one keyword, walking pagination up to the cap."""
    found = {}
    for page in range(1, MAX_PAGES_PER_KEYWORD + 1):
        resp = session.get(
            f"{API_ROOT}/bills",
            params={
                "q": keyword,
                "sort": "latest_action_desc",
                "page": page,
                "per_page": PER_PAGE,
            },
            timeout=30,
        )
        if resp.status_code == 429:
            print(f"  rate limited on '{keyword}' page {page}, backing off", file=sys.stderr)
            time.sleep(5)
            continue
        resp.raise_for_status()
        payload = resp.json()
        results = payload.get("results", [])
        for bill in results:
            bill_id = bill.get("id")
            if bill_id:
                found[bill_id] = bill
        pagination = payload.get("pagination", {})
        max_page = pagination.get("max_page", page)
        if page >= max_page or not results:
            break
        time.sleep(REQUEST_DELAY_SECONDS)
    return found


def fetch_all_bills():
    if not API_KEY:
        print("Missing OPENSTATES_API_KEY environment variable.", file=sys.stderr)
        sys.exit(1)

    session = requests.Session()
    session.headers.update({"X-API-KEY": API_KEY, "User-Agent": "utility-legislation-sweep/1.0"})

    all_bills = {}
    for keyword in KEYWORDS:
        print(f"Searching: {keyword}")
        try:
            batch = fetch_bills_for_keyword(session, keyword)
        except requests.HTTPError as exc:
            print(f"  request failed for '{keyword}': {exc}", file=sys.stderr)
            continue
        print(f"  {len(batch)} result(s)")
        all_bills.update(batch)
        time.sleep(REQUEST_DELAY_SECONDS)
    return all_bills


def load_state():
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text())
    return {}


def save_state(state):
    STATE_FILE.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n")


def bill_fingerprint(bill):
    return bill.get("latest_action_date") or bill.get("updated_at") or ""


def jurisdiction_name(bill):
    jurisdiction = bill.get("jurisdiction")
    if isinstance(jurisdiction, dict):
        return jurisdiction.get("name") or "Unknown"
    return str(jurisdiction) if jurisdiction else "Unknown"


def session_label(bill):
    session = bill.get("session")
    if isinstance(session, dict):
        return session.get("identifier") or session.get("name") or ""
    return str(session) if session else ""


def diff_against_state(all_bills, previous_state):
    new_bills = []
    updated_bills = []
    next_state = dict(previous_state)

    for bill_id, bill in all_bills.items():
        fingerprint = bill_fingerprint(bill)
        record = {
            "fingerprint": fingerprint,
            "identifier": bill.get("identifier"),
            "title": bill.get("title"),
            "jurisdiction": jurisdiction_name(bill),
            "last_seen": datetime.now(timezone.utc).isoformat(),
        }
        prior = previous_state.get(bill_id)
        if prior is None:
            record["first_seen"] = record["last_seen"]
            new_bills.append(bill)
        else:
            record["first_seen"] = prior.get("first_seen", record["last_seen"])
            if prior.get("fingerprint") != fingerprint:
                updated_bills.append(bill)
        next_state[bill_id] = record

    return new_bills, updated_bills, next_state


def sort_key(bill):
    return (jurisdiction_name(bill), bill.get("identifier") or "")


def render_bill_row(bill, badge):
    identifier = html.escape(bill.get("identifier") or "?")
    title = html.escape(bill.get("title") or "(untitled)")
    jurisdiction = html.escape(jurisdiction_name(bill))
    session = html.escape(session_label(bill))
    action_date = html.escape(bill.get("latest_action_date") or "")
    action_desc = html.escape(bill.get("latest_action_description") or "")
    url = html.escape(bill.get("openstates_url") or "#")
    badge_class = "badge-new" if badge == "NEW" else "badge-updated"
    return f"""
    <tr>
      <td class="col-badge"><span class="badge {badge_class}">{badge}</span></td>
      <td class="col-state">{jurisdiction}</td>
      <td class="col-bill"><a href="{url}">{identifier}</a><div class="bill-title">{title}</div></td>
      <td class="col-session">{session}</td>
      <td class="col-action">{action_desc}<div class="action-date">{action_date}</div></td>
    </tr>"""


def render_report(new_bills, updated_bills, run_started):
    run_date = run_started.strftime("%Y-%m-%d")
    run_label = run_started.strftime("%B %d, %Y")
    total = len(new_bills) + len(updated_bills)

    rows = "".join(
        render_bill_row(b, "NEW") for b in sorted(new_bills, key=sort_key)
    ) + "".join(
        render_bill_row(b, "UPDATED") for b in sorted(updated_bills, key=sort_key)
    )

    if total == 0:
        body = '<p class="empty">No new or updated utility legislation since the last sweep.</p>'
    else:
        body = f"""
    <table>
      <thead>
        <tr>
          <th class="col-badge"></th>
          <th class="col-state">State</th>
          <th class="col-bill">Bill</th>
          <th class="col-session">Session</th>
          <th class="col-action">Latest action</th>
        </tr>
      </thead>
      <tbody>{rows}
      </tbody>
    </table>"""

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Utility Legislation Sweep — {run_date}</title>
<style>
  :root {{
    --bg: #f6f5f2;
    --surface: #ffffff;
    --border: #e2e0d8;
    --text: #24231f;
    --muted: #6b6a62;
    --accent: #2f6f5e;
    --new: #2f6f5e;
    --updated: #a8631f;
  }}
  @media (prefers-color-scheme: dark) {{
    :root {{
      --bg: #17181a;
      --surface: #1f2123;
      --border: #34363a;
      --text: #ecebe6;
      --muted: #a3a29b;
      --accent: #5fbfa2;
      --new: #5fbfa2;
      --updated: #e0a458;
    }}
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    font-family: ui-sans-serif, "Segoe UI", system-ui, sans-serif;
    background: var(--bg);
    color: var(--text);
    padding: 40px 20px 80px;
  }}
  .page {{
    max-width: 880px;
    margin: 0 auto;
  }}
  header {{
    margin-bottom: 28px;
  }}
  h1 {{
    font-size: 26px;
    margin: 0 0 6px;
    text-wrap: balance;
  }}
  .meta {{
    color: var(--muted);
    font-size: 14px;
    display: flex;
    gap: 16px;
    flex-wrap: wrap;
  }}
  .meta strong {{
    color: var(--text);
    font-variant-numeric: tabular-nums;
  }}
  table {{
    width: 100%;
    border-collapse: collapse;
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 10px;
    overflow: hidden;
  }}
  th, td {{
    text-align: left;
    padding: 12px 14px;
    border-bottom: 1px solid var(--border);
    vertical-align: top;
    font-size: 14px;
  }}
  thead th {{
    font-size: 11px;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    color: var(--muted);
    background: var(--bg);
  }}
  tbody tr:last-child td {{
    border-bottom: none;
  }}
  .col-badge {{ width: 78px; }}
  .col-state {{ width: 130px; font-weight: 600; }}
  .col-session {{ width: 110px; color: var(--muted); }}
  .badge {{
    display: inline-block;
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.04em;
    padding: 3px 8px;
    border-radius: 999px;
  }}
  .badge-new {{ background: color-mix(in srgb, var(--new) 18%, transparent); color: var(--new); }}
  .badge-updated {{ background: color-mix(in srgb, var(--updated) 18%, transparent); color: var(--updated); }}
  .bill-title {{ color: var(--muted); margin-top: 3px; }}
  .action-date {{ color: var(--muted); font-variant-numeric: tabular-nums; margin-top: 3px; }}
  a {{ color: var(--accent); text-decoration: none; font-weight: 600; }}
  a:hover, a:focus-visible {{ text-decoration: underline; }}
  .empty {{
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 32px;
    text-align: center;
    color: var(--muted);
  }}
  footer {{
    margin-top: 24px;
    color: var(--muted);
    font-size: 12px;
  }}
</style>
</head>
<body>
  <div class="page">
    <header>
      <h1>Utility Legislation Sweep</h1>
      <div class="meta">
        <span>{run_label}</span>
        <span><strong>{len(new_bills)}</strong> new</span>
        <span><strong>{len(updated_bills)}</strong> updated</span>
        <span>Source: Open States (state legislation only)</span>
      </div>
    </header>
    {body}
    <footer>Generated automatically from the Open States API. Search terms: {html.escape(', '.join(KEYWORDS))}.</footer>
  </div>
</body>
</html>
"""


def main():
    run_started = datetime.now(timezone.utc)
    all_bills = fetch_all_bills()
    previous_state = load_state()
    new_bills, updated_bills, next_state = diff_against_state(all_bills, previous_state)

    REPORTS_DIR.mkdir(exist_ok=True)
    report_html = render_report(new_bills, updated_bills, run_started)
    dated_path = REPORTS_DIR / f"{run_started.strftime('%Y-%m-%d')}.html"
    dated_path.write_text(report_html)
    (REPORTS_DIR / "latest.html").write_text(report_html)

    save_state(next_state)

    print(f"\n{len(all_bills)} bill(s) matched across {len(KEYWORDS)} search terms.")
    print(f"{len(new_bills)} new, {len(updated_bills)} updated since last sweep.")
    print(f"Report written to {dated_path}")


if __name__ == "__main__":
    main()
