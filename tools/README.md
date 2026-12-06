# tools/

Every file in this folder is a single-purpose Python script. Stdlib only, no `pip install` needed. Each script is named for the goal it serves, so when Claude (or you) types `ls tools/` or greps for "setup", "config", "catalog", "lint", etc., the right file shows up on the first match.

## Quick reference (intent → tool)

### Financial math (P5-money)

| When you want to… | Run |
|---|---|
| Calculate a loan or equipment-finance repayment (pmt, ipmt, ppmt) | `python tools/finance_calc.py pmt --rate 0.01 --nper 12 --pv 10000` |
| Calculate straight-line (prime-cost) depreciation | `python tools/finance_calc.py sln --cost 10000 --salvage 1000 --life 5` |
| Calculate declining-balance (diminishing-value) depreciation | `python tools/finance_calc.py db  --cost 10000 --salvage 1000 --life 5 --period 1` |
| Calculate double-declining-balance depreciation | `python tools/finance_calc.py ddb --cost 10000 --salvage 0    --life 5 --period 1` |

**finance_calc.py** wraps numpy-financial (BSD-3-Clause, MIT/BSD/MPL-clean, no AGPL/GPL) for loan
functions (pmt, ipmt, ppmt) and implements the depreciation formulas directly (sln, db, ddb) using
the public financial standard, because numpy-financial 1.0 removed those functions. The load-bearing
consumer is `profit-per-job` (forthcoming P5 app). Each subcommand writes `{"result": <float>}` JSON
to stdout. Missing-lib: exits 2 with `BOS_MISSING_DEP: numpy-financial` to stderr.

### Foundations

| When you want to… | Run |
|---|---|
| Set up TrustPager API access for the first time | `python tools/setup.py` |
| Also install the optional extras pack (remembered for updates) | `python tools/setup.py --with-extras` |
| Add one skill from the extras pack (remembered for updates) | `python tools/setup.py --extra <name>` |
| List the skills in the extras pack | `python tools/run.py --extras` |
| See what API key is stored / clear it / clear the cache | `python tools/config.py` |
| Verify your install is healthy (after setup, or when something breaks) | `python tools/check-install.py` |
| Browse all TrustPager API resources and their endpoints | `python tools/list-endpoints.py` |
| See the full schema of one endpoint (params, scopes, doc URL) | `python tools/inspect-endpoint.py <resource>` |
| Find the endpoint + ready-to-run command for a goal ("can it send an SMS?") | `python tools/find-capability.py "send an sms"` |
| Call any endpoint directly (GET, POST, PATCH, PUT, DELETE; reads free, writes need `--confirm`) | `python tools/api.py GET opportunities --limit 20` |
| Validate a Claude Code skill folder before committing | `python tools/lint-skill.py skills/<name>` |
| Run a skill against a mock fixture (offline, no credits) | `python tools/test-skill.py <name>` |
| Lint a nurture sequence against the house style (live queue or drafts) | `python tools/lint-sequence.py --queue <id>` |
| See the audit trail of every write BOS made | `python tools/journal.py` |

### Business audits (read-only: useful by themselves, also called by skills)

| When you want to… | Run |
|---|---|
| Audit pipeline health: stuck deals, drop-offs, value by stage | `python tools/audit-pipeline.py` |
| Audit contact data quality: duplicates, missing emails, dormant | `python tools/audit-contacts.py` |
| Find data gaps: opps without contacts, overdue tasks, etc. | `python tools/find-gaps.py` |

### Marketing strategy bulk dumps (read-only: feed the strategy skills)

| When you want to… | Run |
|---|---|
| Dump workspace as JSON (pipelines, automations, queues, opps, companies, contacts) into a frozen snapshot for AI to read offline | `python tools/dump-crm-bundle.py` |
| Dump ≥5min call + meeting transcripts as Markdown: verbatim customer voice for synthesis | `python tools/dump-transcripts.py` |

### Workflow scripts (`skills/<name>/fetch.py`, run through the launcher)

Each one shows what it would do first and changes nothing without `--confirm`.

| When you want to… | Run |
|---|---|
| See one pipeline, or all of them: money per stage, what moved, what is stuck, won and lost | `python ~/.claude/bos-run.py pipeline-status` |
| Build a call sheet of quiet leads worth ringing again | `python ~/.claude/bos-run.py who-to-call-back` |
| Put a quote's lines on an opportunity and raise the work orders | `python ~/.claude/bos-run.py turn-quote-into-job quote.csv --name "<job name>"` |
| Send one email to a whole list (draft, test, then schedule or send) | `python ~/.claude/bos-run.py send-email-blast audiences` |
| Keep an Auto Sequence in step with one sequence file | `python ~/.claude/bos-run.py wire-nurture-sequence list` |
| Create a client portal from a design, or change one from a text file | `python ~/.claude/bos-run.py set-up-a-portal templates` |
| Check every client portal: who can get in, what each shows, what is wrong | `python ~/.claude/bos-run.py check-my-portals` |
| Check every voice agent and phone number | `python ~/.claude/bos-run.py check-my-voice-agents` |
| Research keywords and competitors for a site or topic (costs credits) | `python ~/.claude/bos-run.py research-my-keywords --seeds "<topic>"` |
| Health-check every live automation | `python ~/.claude/bos-run.py audit-my-automations` |
| Draft a one-to-one email to a lead, queued for approval | `python ~/.claude/bos-run.py send-email "<who>"` |
| Run every workflow script against a real workspace, writes refused | `python tools/check-scripts-live.py` |

### Client website repos (Astro sites built for TrustPager's website editor)

| When you want to… | Run |
|---|---|
| Find .map()-rendered content the website editor can't select/edit | `python tools/check-editable-elements.py <site-repo>` (add `--all <parent-folder>` to scan every site under it) |

## The default set and the extras pack

The default install is `skills/` plus the tools in this folder. The optional extras pack lives in `extras/`: `extras/skills/` (video, social content, ads, general coaching), `extras/tools/` (tools only those skills use) and `extras/studio/` (the render studios). `skill_paths.py` is the one place that knows this layout: `run.py`, `test-skill.py`, `registry-generator.py`, `export-capabilities.py` and `setup.py` all find skills through it or the same two folders, default first, then extras.

Shared helpers the workflow scripts import (not run on their own): `email_text.py` (how an email's body is read: the latest sent email gets the thread preview, otherwise the HTML body as text, paragraphs kept; used by check-my-inbox and wrap-up-a-call), `portal_design.py` (a portal's own changes from its design, used by set-up-a-portal and check-my-portals), `help_markdown.py` (help article to Markdown, used by update-docs) and `regional.py`.

| When you want to… | Run |
|---|---|
| Find where a channel's views stepped up (extras: YouTube research) | `python ~/.claude/bos-run.py tool channel_breakdown <dump.jsonl>` (file: `extras/tools/channel_breakdown.py`) |
| Copy your brand logo and favicons into every render studio (extras) | `python extras/tools/sync-brand.py` |

`run.py tool <name>` looks in `tools/` first, then `extras/tools/`, so a skill calls an extras tool the same way as any other. A tool moves to `extras/tools/` only when nothing in the default set (no default skill, the engine, the installer, a test of a default tool) uses it.

## How they work together

```
First run:
  setup.py            (one-time auth bootstrap)
   └─→ check-install.py   (confirm everything's connected)

Day-to-day:
  Any skill in skills/<name>/ (or extras/skills/<name>/) imports from trustpager_api.py.

Building / debugging skills:
  list-endpoints.py   →  find the API surface you need
  inspect-endpoint.py →  pin down the exact params + scopes
  lint-skill.py       →  sanity-check the skill folder
  test-skill.py       →  run it against a fixture, no API calls

Maintenance:
  config.py           →  show or clear stored API key / catalog cache
```

## The shared library

`trustpager_api.py` is the one file every script (and every skill) imports. It owns:

- **Auth + HTTP**: `api_get`, `api_post`, `api_patch`, `api_put`, `api_delete`, `idempotent_post`, key resolution, friendly errors for 401 / 402 / 403 / 422 / 429 / 5xx. A rate-limited call waits and says so on stderr.
- **Reads at scale**: `paginate(path)` (auto-follows `next_cursor`), `parallel_get([...])` (concurrent fan-out).
- **Writes at scale**: `bulk_apply(write_fn, items)` with per-item error collection and a queued-approval bucket.
- **202 / approval queue**: writes that need your approval return `ApprovalPending(approval_id, body)`, not an error. Skills can `.poll()` for execution.
- **Write journal**: every `api_post` / `api_patch` / `api_put` / `api_delete` / `idempotent_post` is appended to `~/.claude/bos-journal/YYYY-MM-DD.jsonl` (status: done / awaiting-approval / error). Reads are never journaled. This is what makes "BOS logs what it did" real and inspectable. Read it with `tools/journal.py`; disable with `BOS_JOURNAL=0`.
- **Catalog**: `get_catalog()` (24h cached), `resolve_path(resource_id, method, action, path_contains, ids)` (`ids=2` for a record inside a record, such as a step in a sequence), `fill_path(path, *ids)`, `inspect_endpoint(...)`. So skill code never hardcodes a path that might drift.
- **Helpers**: `now_utc`, `parse_iso`, `days_since`, `group_count`, `top_n_by`, `log`, `emit_json`, `emit_error_and_exit`.

Skills add this once at the top:

```python
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "tools"))
from trustpager_api import api_get, paginate, parallel_get, BOSError, ...
```

(A script in `extras/skills/<name>/` sits one folder deeper, so it climbs one more `.parent`.)

## Naming conventions

- **Lower-kebab-case** filenames (`list-endpoints.py`, not `listEndpoints.py`). Easier to grep and read in `ls`.
- **Verb-noun** order (`list-endpoints`, `inspect-endpoint`, `check-install`). Reads like an imperative: what the script *does*.
- **No vendor / project prefixes** (no `tp-`, no `bos-`). The folder is the namespace.
- The shared library is **snake_case** (`trustpager_api`) because Python imports it as a module; kebab-case wouldn't import.

## Adding a new tool

1. Create `tools/<verb>-<noun>.py`.
2. First 12 lines of the file = a top-of-file docstring with:
   - One-line summary (becomes the script's `argparse` description).
   - "When to use": bullet list of scenarios.
   - "What it does": bullet list of effects.
   - "Usage": exact invocation examples.
3. Import `trustpager_api` if you need API access; otherwise pure stdlib.
4. Add a row to the table above.
5. If it's a domain-specific tool (works with one type of data: opportunities, contacts, etc.), say so in the docstring so AI greps land here.
