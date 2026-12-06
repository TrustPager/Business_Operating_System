#!/usr/bin/env python3
"""check-my-inbox: pull the workspace's recent emails into one master CSV.

Reads every email thread with activity in the last N days (default 7), then
every message on those threads (received and sent), and appends the messages
that are not already saved to a single CSV. Then it reports what is NEW since
the last run, unread first, so the owner can sort urgent from routine.

Per message it records: date, direction, the linked opportunity's pipeline and
stage, from, to, linked client, subject, body and attachment file names (names
only, the files themselves are never downloaded).

Incremental by design: a message id already in the CSV is never written again,
and a thread whose messages are all saved is not fetched again. Running it
twice in a row appends nothing the second time.

Read only: this script only ever sends GET requests. It never marks an email
as read, never replies and never changes the workspace.

Groups: --group "Sales=Sales,Leads" (repeatable) sorts the new emails into named
groups by the pipelines their opportunity sits in. The first group whose pipelines
match wins; everything else is "Other". --save-groups keeps the groups as this
workspace's default (a small JSON file beside the CSV), so later runs use them
without the options. Each row's group is saved in the CSV's `group` column.

An existing CSV in an older column layout is upgraded in place: the original is
first copied beside it with a dated name, then every row and every message id is
carried into the current columns (an old `date_aest` becomes `date_local`, an old
`category` becomes `group`, columns this script does not know are kept at the end).

Known limit: the API returns the full text of received emails. For sent emails
it often returns no body, so those rows hold the thread preview when the sent
email is the latest message, otherwise a short placeholder (the shared rules in
tools/email_text.py, also used by wrap-up-a-call).

Usage:
    python skills/check-my-inbox/fetch.py
    python skills/check-my-inbox/fetch.py --days 14
    python skills/check-my-inbox/fetch.py --csv ~/Documents/inbox.csv
    python skills/check-my-inbox/fetch.py --json            # new messages as JSON
    python skills/check-my-inbox/fetch.py --pipeline Sales  # callout for one pipeline
    python skills/check-my-inbox/fetch.py --group "Sales=Sales,Leads" --group "Jobs=Jobs" --save-groups
    python skills/check-my-inbox/fetch.py --workspace NAME  # another saved workspace

Output:
    The CSV (default ./trustpager-work/inbox/inbox-emails.csv, utf-8-sig so a
    spreadsheet opens it cleanly). Progress goes to stderr, the callout (or the
    JSON document with --json) goes to stdout.

Auth: TRUSTPAGER_API_KEY env var or ~/.claude/bos.json (see tools/trustpager_api.py).
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import shutil
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "tools"))
from trustpager_api import (  # noqa: E402
    BOSError, add_workspace_arg, emit_error_and_exit, emit_json,
    force_utf8_stdout, log, now_utc, paginate, parallel_get, parse_iso,
    resolve_path, use_workspace,
)
from email_text import message_body  # noqa: E402


SKILL = "check-my-inbox"

DEFAULT_CSV_DIR = Path("trustpager-work") / "inbox"
PAGE_LIMIT = 100            # the API's largest page
MAX_THREAD_PAGES = 50       # safety net: 50 pages of 100 threads
MAX_MESSAGE_PAGES = 10      # safety net: 1,000 messages on one thread
STOP_AFTER_OLDER = 100      # threads arrive newest first; stop after this many older ones in a row
BATCH_SIZE = 16             # threads fetched per parallel batch (the CSV is saved after each)
BODY_CAP = 30000            # a spreadsheet cell holds about 32,767 characters
OTHER_GROUP = "Other"

FIELDNAMES = [
    "message_id", "date_local", "direction", "pipeline", "group", "from", "to", "client",
    "subject", "body", "attachments", "unread", "thread_id",
    "linked_contacts", "pulled_at",
]
# Column names an older version of this CSV used, and the column each became.
OLD_COLUMNS = {"date_aest": "date_local", "date": "date_local", "category": "group"}

_PARAM_RE = re.compile(r":[A-Za-z_]+")


# ----------------------------------------------------------------------- helpers

def fill_path(template: str, value: str) -> str:
    """Put an id into the one :param slot of a catalog path."""
    return _PARAM_RE.sub(str(value), template, count=1)


def to_local(value: Any) -> str:
    """An API timestamp shown in this machine's own timezone."""
    dt = parse_iso(value) if isinstance(value, str) else None
    return dt.astimezone().strftime("%Y-%m-%d %H:%M") if dt else ""


def addr(name: Any, email: Any) -> str:
    name = (name or "").strip()
    email = (email or "").strip()
    if name and email and name.lower() != email.lower():
        return f"{name} <{email}>"
    return email or name


def person_name(contact: dict[str, Any]) -> str:
    first = (contact.get("first_name") or "").strip()
    last = (contact.get("last_name") or "").strip()
    return f"{first} {last}".strip()


def derive_client(linked: dict[str, Any]) -> str:
    """Best label for who this is about: the opportunity, else the customer, else a contact."""
    for deal in linked.get("deals") or []:
        if (deal.get("name") or "").strip():
            return deal["name"].strip()
    for customer in linked.get("customers") or []:
        if (customer.get("name") or "").strip():
            return customer["name"].strip()
    for contact in linked.get("contacts") or []:
        label = person_name(contact) or (contact.get("email") or "").strip()
        if label:
            return label
    return ""


def linked_contacts_str(linked: dict[str, Any]) -> str:
    out = [addr(person_name(c), c.get("email")) for c in (linked.get("contacts") or [])]
    return "; ".join(x for x in out if x)


def attachments_str(msg: dict[str, Any]) -> str:
    atts = msg.get("attachments") or []
    names = [(a.get("name") or a.get("filename") or "file") for a in atts if isinstance(a, dict)]
    if names:
        return "; ".join(names)
    if msg.get("has_attachment"):
        return (msg.get("attachment_filename") or "yes").strip()
    return ""


def placement_label(placement: dict[str, Any]) -> str:
    pipeline = ((placement.get("crm_pipelines") or {}).get("name") or "").strip()
    stage = ((placement.get("crm_pipeline_stages") or {}).get("name") or "").strip()
    if pipeline and stage:
        return f"{pipeline} ({stage})"
    return pipeline or stage


# ----------------------------------------------------------------------- fetch

def fetch_threads_in_window(threads_path: str, cutoff: datetime, quiet: bool) -> list[dict[str, Any]]:
    """Threads arrive newest first; keep those active since the cutoff and stop once they run older."""
    in_window: list[dict[str, Any]] = []
    older_run = 0
    seen = 0
    for thread in paginate(threads_path, max_pages=MAX_THREAD_PAGES, limit=PAGE_LIMIT):
        seen += 1
        last_at = parse_iso(thread.get("last_message_at"))
        if last_at and last_at >= cutoff:
            in_window.append(thread)
            older_run = 0
            continue
        older_run += 1
        if older_run >= STOP_AFTER_OLDER:
            break
    else:
        if seen >= MAX_THREAD_PAGES * PAGE_LIMIT:
            log(SKILL, f"stopped at the {seen} most recent threads; use a shorter --days "
                       f"to be sure nothing is skipped", quiet=quiet)
    return in_window


def fetch_messages(messages_template: str, batch: list[dict[str, Any]],
                   quiet: bool) -> dict[str, list[dict[str, Any]]]:
    """All messages for a batch of threads, keyed by thread id."""
    paths = {t["id"]: fill_path(messages_template, t["id"]) for t in batch}
    results = parallel_get([(p, {"limit": PAGE_LIMIT}) for p in paths.values()])
    out: dict[str, list[dict[str, Any]]] = {}
    for tid, path in paths.items():
        page = results.get(path) or {}
        if page.get("error"):
            log(SKILL, f"  ! could not read thread {tid}: {page['error'].splitlines()[0]}", quiet=quiet)
            continue
        msgs = list(page.get("data") or [])
        if (page.get("pagination") or {}).get("has_more"):
            # A long thread: read it page by page (the id check below drops repeats).
            msgs = list(paginate(path, max_pages=MAX_MESSAGE_PAGES, limit=PAGE_LIMIT))
        out[tid] = msgs
    return out


def fetch_pipeline_labels(opportunity_template: str, deal_ids: list[str],
                          known: dict[str, dict[str, Any]], quiet: bool) -> None:
    """Fill `known` with deal id -> {"label": "Pipeline (Stage); ...", "pipelines": [names]}."""
    todo = [d for d in dict.fromkeys(deal_ids) if d and d not in known]
    if not todo:
        return
    paths = {d: fill_path(opportunity_template, d) for d in todo}
    results = parallel_get([(p, {}) for p in paths.values()])
    for deal_id, path in paths.items():
        resp = results.get(path) or {}
        if resp.get("error"):
            log(SKILL, f"  ! could not read opportunity {deal_id}: "
                       f"{resp['error'].splitlines()[0]}", quiet=quiet)
            known[deal_id] = {"label": "", "pipelines": []}
            continue
        opp = resp.get("data") if isinstance(resp.get("data"), dict) else resp
        placements = opp.get("placements") or []
        labels = [placement_label(p) for p in placements]
        names = [((p.get("crm_pipelines") or {}).get("name") or "").strip() for p in placements]
        known[deal_id] = {"label": "; ".join(dict.fromkeys(x for x in labels if x)),
                          "pipelines": list(dict.fromkeys(n for n in names if n))}


# ----------------------------------------------------------------------- groups

def parse_groups(items: list[str]) -> list[dict[str, Any]]:
    """--group "Name=Pipeline A,Pipeline B" options as [{"name", "pipelines"}], in order."""
    groups: list[dict[str, Any]] = []
    for item in items:
        name, sep, pipes = item.partition("=")
        name = name.strip()
        pipelines = [p.strip() for p in pipes.split(",") if p.strip()]
        if not sep or not name or not pipelines:
            raise BOSError(f'--group needs "Group name=Pipeline,Pipeline", not "{item}".')
        if name.lower() == OTHER_GROUP.lower():
            raise BOSError(f'"{OTHER_GROUP}" is the group for everything that matches no other group: '
                           f'pick another name.')
        if any(g["name"].lower() == name.lower() for g in groups):
            raise BOSError(f'The group "{name}" is given twice. Put all its pipelines in one --group.')
        groups.append({"name": name, "pipelines": pipelines})
    return groups


def groups_file(workspace: str | None) -> Path:
    """This workspace's saved groups: ./trustpager-work/inbox/inbox-groups[-<workspace>].json."""
    if workspace:
        safe = re.sub(r"[^A-Za-z0-9._-]+", "-", workspace).strip("-") or "workspace"
        return DEFAULT_CSV_DIR / f"inbox-groups-{safe}.json"
    return DEFAULT_CSV_DIR / "inbox-groups.json"


def load_saved_groups(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise BOSError(f"The saved groups in {path} could not be read ({e}). Fix or delete that file.") from None
    items = data.get("groups") if isinstance(data, dict) else None
    if not isinstance(items, list):
        raise BOSError(f'{path} must hold {{"groups": [{{"name": ..., "pipelines": [...]}}]}}.')
    return parse_groups([f"{g.get('name', '')}={','.join(str(p) for p in g.get('pipelines') or [])}"
                         for g in items if isinstance(g, dict)])


def save_groups(path: Path, groups: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"groups": groups}, indent=2) + "\n", encoding="utf-8")


def group_for(pipelines: list[str], groups: list[dict[str, Any]]) -> str:
    """The first group naming any of these pipelines (case is ignored), else Other. '' with no groups."""
    if not groups:
        return ""
    have = {p.strip().lower() for p in pipelines if p}
    for g in groups:
        if any(p.lower() in have for p in g["pipelines"]):
            return g["name"]
    return OTHER_GROUP


# ----------------------------------------------------------------------- rows

def build_row(msg: dict[str, Any], thread: dict[str, Any], client: str, contacts: str,
              pipeline: str, group: str, pulled_at: str) -> dict[str, str]:
    inbound = msg.get("direction") == "inbound"
    body, source = message_body(msg, thread, cap=BODY_CAP)
    if inbound:
        frm = addr(msg.get("from_name"), msg.get("from_email"))
        to = addr(msg.get("to_name"), msg.get("to_email"))
        if source == "none":
            body = ""
    else:
        frm = addr(msg.get("sender_name"), msg.get("sender_email"))
        to = addr(msg.get("recipient_name"), msg.get("recipient_email"))

    return _safe_cells({
        "message_id": f"{'in' if inbound else 'out'}:{msg.get('id')}",
        "date_local": to_local(msg.get("created_at")),
        "direction": "incoming" if inbound else "sent",
        "pipeline": pipeline,
        "group": group,
        "from": frm,
        "to": to,
        "client": client,
        "subject": (msg.get("subject") or thread.get("subject") or "").strip(),
        "body": body,
        "attachments": attachments_str(msg),
        "unread": "UNREAD" if thread.get("is_read") is False else "",
        "thread_id": thread.get("id") or "",
        "linked_contacts": contacts,
        "pulled_at": pulled_at,
    })


def _safe_cells(row: dict[str, str]) -> dict[str, str]:
    """Stop a spreadsheet program running email text as a formula.

    Anyone can send an email whose subject starts with "=" or "@". Opened in a
    spreadsheet, such a cell runs as a formula and can send other rows away. A
    leading apostrophe makes the program show it as plain text.
    """
    return {k: ("'" + v if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r") else v)
            for k, v in row.items()}


# ----------------------------------------------------------------------- the CSV

def upgraded_header(old: list[str]) -> list[str] | None:
    """The header an older CSV becomes: the current columns, then any column this script does not know."""
    if "message_id" not in old:
        return None
    known = set(FIELDNAMES) | set(OLD_COLUMNS)
    extras = [c for c in old if c and c not in known]
    return FIELDNAMES + extras


def upgraded_row(row: dict[str, Any]) -> dict[str, str]:
    out = {k: (v if v is not None else "") for k, v in row.items() if k}
    for old, new in OLD_COLUMNS.items():
        if old in out:
            value = out.pop(old)
            if not out.get(new):
                out[new] = value
    return out


def backup_path(csv_path: Path, today: str) -> Path:
    base = csv_path.with_name(f"{csv_path.stem}.pre-upgrade-{today}{csv_path.suffix}")
    n = 2
    while base.exists():
        base = csv_path.with_name(f"{csv_path.stem}.pre-upgrade-{today}-{n}{csv_path.suffix}")
        n += 1
    return base


def upgrade_csv(csv_path: Path, old_header: list[str], quiet: bool) -> Path:
    """Rewrite an older-layout CSV in the current columns, after copying the original beside it.

    Every row and every message id is kept; the copy is checked against the original before
    the original is replaced, so a failed run leaves the file exactly as it was.
    """
    header = upgraded_header(old_header)
    if header is None:
        raise BOSError(f"{csv_path} is not an inbox CSV (it has no message_id column). "
                       f"Pass --csv with another file name, or move that file out of the way.")
    backup = backup_path(csv_path, datetime.now().strftime("%Y-%m-%d"))
    shutil.copy2(csv_path, backup)
    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        old_rows = list(csv.DictReader(f))
    temp = csv_path.with_name(csv_path.name + ".upgrading")
    with temp.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=header, restval="", extrasaction="ignore")
        writer.writeheader()
        for row in old_rows:
            writer.writerow(upgraded_row(row))
    with temp.open("r", encoding="utf-8-sig", newline="") as f:
        new_rows = list(csv.DictReader(f))
    if (len(new_rows) != len(old_rows)
            or [r.get("message_id") for r in new_rows] != [r.get("message_id") for r in old_rows]):
        temp.unlink(missing_ok=True)
        raise BOSError(f"Upgrading {csv_path} did not keep every row, so it was left unchanged. "
                       f"The copy {backup} is safe to delete.")
    os.replace(temp, csv_path)
    log(SKILL, f"upgraded {csv_path} to the current columns ({len(new_rows)} rows kept); "
               f"the original is saved as {backup}", quiet=quiet)
    return backup


def read_existing(csv_path: Path, upgrade: bool, quiet: bool
                  ) -> tuple[set[str], dict[str, int], list[str], Path | None]:
    """(message ids already saved, thread id -> saved row count, the file's header, backup made).

    A CSV in an older layout is upgraded first when `upgrade` is true (a run that saves);
    a run that does not save reads it as it is and changes nothing.
    """
    seen: set[str] = set()
    thread_counts: dict[str, int] = {}
    backup = None
    if not csv_path.exists() or csv_path.stat().st_size == 0:
        return seen, thread_counts, FIELDNAMES, backup
    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        header = list(csv.DictReader(f).fieldnames or [])
    if header[:len(FIELDNAMES)] != FIELDNAMES:
        if upgraded_header(header) is None:
            raise BOSError(f"{csv_path} is not an inbox CSV (it has no message_id column). "
                           f"Pass --csv with another file name, or move that file out of the way.")
        if upgrade:
            backup = upgrade_csv(csv_path, header, quiet)
            header = upgraded_header(header) or FIELDNAMES
        else:
            log(SKILL, f"{csv_path} uses an older column layout; a run that saves upgrades it "
                       f"(after copying the original beside it)", quiet=quiet)
    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            mid = row.get("message_id")
            if mid:
                seen.add(mid)
                tid = row.get("thread_id") or ""
                thread_counts[tid] = thread_counts.get(tid, 0) + 1
    return seen, thread_counts, header, backup


def default_csv_path(workspace: str | None) -> Path:
    """One CSV per workspace, so two workspaces never mix in one file."""
    if workspace:
        safe = re.sub(r"[^A-Za-z0-9._-]+", "-", workspace).strip("-") or "workspace"
        return DEFAULT_CSV_DIR / f"inbox-emails-{safe}.csv"
    return DEFAULT_CSV_DIR / "inbox-emails.csv"


# ----------------------------------------------------------------------- run

def check_group_names(groups: list[dict[str, Any]], quiet: bool) -> list[str]:
    """Group pipeline names that are not a pipeline in this workspace (most likely a typing slip)."""
    if not groups:
        return []
    try:
        names = {str(p.get("name") or "").strip().lower()
                 for p in paginate(resolve_path("pipelines"), max_pages=5, limit=PAGE_LIMIT)}
    except BOSError as e:
        log(SKILL, f"  ! could not list pipelines to check the group names: {str(e).splitlines()[0]}",
            quiet=quiet)
        return []
    unknown = [f'{g["name"]}: "{p}"' for g in groups for p in g["pipelines"] if p.lower() not in names]
    for u in unknown:
        log(SKILL, f"  ! group pipeline is not a pipeline in this workspace: {u}", quiet=quiet)
    return unknown


def collect(args: argparse.Namespace, csv_path: Path, groups: list[dict[str, Any]],
            quiet: bool) -> dict[str, Any]:
    now = now_utc()
    cutoff = now - timedelta(days=args.days)
    pulled_at = now.astimezone().strftime("%Y-%m-%d %H:%M")

    threads_path = resolve_path("email", path_contains="threads")
    messages_template = resolve_path("email", action="get", path_contains="messages")
    opportunity_template = resolve_path("opportunities", action="get")

    seen, thread_counts, header, backup = read_existing(csv_path, upgrade=not args.no_save, quiet=quiet)
    log(SKILL, f"already saved: {len(seen)} messages across {len(thread_counts)} threads", quiet=quiet)
    unknown_pipelines = check_group_names(groups, quiet)

    log(SKILL, f"finding threads active since {cutoff.astimezone():%Y-%m-%d %H:%M}...", quiet=quiet)
    threads = fetch_threads_in_window(threads_path, cutoff, quiet)
    log(SKILL, f"  {len(threads)} thread(s) active in the last {args.days} days", quiet=quiet)

    # Skip threads whose every message is already saved (the cheap incremental path).
    todo = [t for t in threads
            if not (thread_counts.get(t.get("id"), 0) > 0
                    and thread_counts.get(t.get("id"), 0) >= (t.get("message_count") or 0))]
    log(SKILL, f"  {len(todo)} thread(s) have messages to check", quiet=quiet)

    new_rows: list[dict[str, str]] = []
    sort_keys: dict[str, str] = {}
    pipeline_by_deal: dict[str, dict[str, Any]] = {}
    out_file = None
    writer = None
    if not args.no_save and todo:
        csv_path.parent.mkdir(parents=True, exist_ok=True)
        write_header = not csv_path.exists() or csv_path.stat().st_size == 0
        out_file = csv_path.open("a", encoding="utf-8-sig" if write_header else "utf-8", newline="")
        writer = csv.DictWriter(out_file, fieldnames=FIELDNAMES if write_header else header,
                                restval="", extrasaction="ignore")
        if write_header:
            writer.writeheader()

    try:
        for start in range(0, len(todo), BATCH_SIZE):
            batch = todo[start:start + BATCH_SIZE]
            messages = fetch_messages(messages_template, batch, quiet)
            fresh: list[tuple[dict[str, Any], dict[str, Any]]] = []
            for thread in batch:
                for msg in messages.get(thread["id"], []):
                    mid = f"{'in' if msg.get('direction') == 'inbound' else 'out'}:{msg.get('id')}"
                    if mid in seen:
                        continue
                    seen.add(mid)
                    fresh.append((thread, msg))
            # Pipelines are looked up only for threads that really have a new message.
            fetch_pipeline_labels(
                opportunity_template,
                [d.get("id") for thread, _ in fresh
                 for d in ((thread.get("linked_entities") or {}).get("deals") or [])],
                pipeline_by_deal, quiet)
            for thread, msg in fresh:
                linked = thread.get("linked_entities") or {}
                found = [pipeline_by_deal.get(d.get("id")) or {} for d in (linked.get("deals") or [])]
                pipeline = "; ".join(dict.fromkeys(x for f in found
                                                   for x in str(f.get("label") or "").split("; ") if x))
                names = [n for f in found for n in (f.get("pipelines") or [])]
                row = build_row(msg, thread, derive_client(linked), linked_contacts_str(linked),
                                pipeline, group_for(names, groups), pulled_at)
                sort_keys[row["message_id"]] = str(msg.get("created_at") or "")
                new_rows.append(row)
                if writer:
                    writer.writerow(row)
            if out_file:
                out_file.flush()   # a run cut short keeps what it already saved
            if len(todo) > BATCH_SIZE:
                log(SKILL, f"  checked {min(start + BATCH_SIZE, len(todo))}/{len(todo)} threads, "
                           f"{len(new_rows)} new so far", quiet=quiet)
    finally:
        if out_file:
            out_file.close()

    new_rows.sort(key=lambda r: sort_keys.get(r["message_id"], ""), reverse=True)
    incoming = [r for r in new_rows if r["direction"] == "incoming"]
    by_group: dict[str, int] = {}
    if groups:
        for name in [g["name"] for g in groups] + [OTHER_GROUP]:
            by_group[name] = sum(1 for r in new_rows if r["group"] == name)
    return {
        "generated_at": now.isoformat(),
        "window_days": args.days,
        "csv": str(csv_path),
        "saved": not args.no_save,
        "upgraded_from": str(backup) if backup else None,
        "groups": groups,
        "unknown_group_pipelines": unknown_pipelines,
        "headline": {
            "new_total": len(new_rows),
            "new_incoming": len(incoming),
            "new_unread": sum(1 for r in incoming if r["unread"]),
            "new_sent": len(new_rows) - len(incoming),
            "threads_in_window": len(threads),
            "by_group": by_group,
        },
        "new_messages": new_rows,
    }


def print_rows(incoming: list[dict[str, str]], sent: list[dict[str, str]], indent: str = "") -> None:
    if incoming:
        print(f"\n{indent}NEW INCOMING (unread first, then newest first):")
        for r in sorted(incoming, key=lambda r: 0 if r["unread"] else 1):
            flag = "[UNREAD] " if r["unread"] else "         "
            who = r["from"] or "(unknown sender)"
            client = f"  [{r['client']}]" if r["client"] else ""
            pipeline = f"  {{{r['pipeline']}}}" if r["pipeline"] else ""
            att = f"  (attached: {r['attachments']})" if r["attachments"] else ""
            print(f"{indent}  {flag}{r['date_local']}  {who}{client}{pipeline}")
            print(f"{indent}           {r['subject'] or '(no subject)'}{att}")
    if sent:
        print(f"\n{indent}NEW SENT:")
        for r in sent:
            print(f"{indent}     {r['date_local']}  to {r['to'] or '(unknown)'}   "
                  f"{r['subject'] or '(no subject)'}")


def print_callout(result: dict[str, Any], pipeline_filter: str | None) -> None:
    rows = result["new_messages"]
    days = result["window_days"]
    line = "=" * 72
    print(line)
    if result.get("upgraded_from"):
        print(f"The CSV was upgraded to the current columns. The original is kept as "
              f"{result['upgraded_from']}")
    if not rows:
        print(f"No new emails in the last {days} days. You are all caught up.")
        print(f"    CSV: {result['csv']}")
        return

    shown = rows
    if pipeline_filter:
        needle = pipeline_filter.lower()
        shown = [r for r in rows if needle in r["pipeline"].lower()]
    incoming = [r for r in shown if r["direction"] == "incoming"]
    sent = [r for r in shown if r["direction"] == "sent"]
    unread = [r for r in incoming if r["unread"]]

    label = f' email(s) in "{pipeline_filter}"' if pipeline_filter else " email(s)"
    print(f"{len(shown)} NEW{label} since last run: {len(incoming)} incoming "
          f"({len(unread)} unread), {len(sent)} sent.")
    print(f"    CSV: {result['csv']}" + ("" if result["saved"] else "  (not saved, --no-save)"))
    if pipeline_filter and len(shown) < len(rows):
        print(f"    {len(rows) - len(shown)} more new email(s) are outside that pipeline. "
              f"Leave off --pipeline to see them.")
    for u in result.get("unknown_group_pipelines") or []:
        print(f"    Check the group: {u} is not a pipeline in this workspace.")
    groups = result.get("groups") or []
    if groups:
        counts = ", ".join(f"{name} {sum(1 for r in shown if r['group'] == name)}"
                           for name in [g["name"] for g in groups] + [OTHER_GROUP])
        print(f"    By group: {counts}.")
    print(line)

    if not groups:
        print_rows(incoming, sent)
        return
    for name in [g["name"] for g in groups] + [OTHER_GROUP]:
        g_in = [r for r in incoming if r["group"] == name]
        g_out = [r for r in sent if r["group"] == name]
        if not g_in and not g_out:
            continue
        g_unread = sum(1 for r in g_in if r["unread"])
        print(f"\n## {name.upper()}: {len(g_in)} incoming ({g_unread} unread), {len(g_out)} sent")
        print_rows(g_in, g_out, indent="  ")


def main() -> int:
    force_utf8_stdout()
    parser = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    parser.add_argument("--days", type=int, default=7,
                        help="How many days back to look (default 7)")
    parser.add_argument("--csv", default=None, metavar="PATH",
                        help="Where the master CSV lives (default "
                             "./trustpager-work/inbox/inbox-emails.csv in the current folder)")
    parser.add_argument("--json", action="store_true",
                        help="Print the new messages as JSON instead of the text callout")
    parser.add_argument("--pipeline", default=None, metavar="NAME",
                        help="Only list new emails whose opportunity sits in a pipeline "
                             "with this text in its name (the CSV still stores everything)")
    parser.add_argument("--group", action="append", default=[], metavar="NAME=PIPELINES",
                        help='Sort new emails into a named group by pipeline, e.g. '
                             '"Sales=Sales,Leads". Repeatable; the first matching group wins, '
                             'the rest go to "Other".')
    parser.add_argument("--save-groups", action="store_true",
                        help="Keep the --group options as this workspace's default "
                             "(./trustpager-work/inbox/inbox-groups.json)")
    parser.add_argument("--no-groups", action="store_true",
                        help="Ignore the saved default groups for this run")
    parser.add_argument("--no-save", action="store_true",
                        help="Report what is new without writing to the CSV")
    parser.add_argument("--json-only", action="store_true",
                        help="Suppress stderr progress logs")
    add_workspace_arg(parser)
    args = parser.parse_args()
    use_workspace(args)

    if args.days < 1:
        emit_error_and_exit("--days must be 1 or more", code=2)
    if args.save_groups and not args.group:
        emit_error_and_exit("--save-groups needs the --group options to save", code=2)
    csv_path = Path(args.csv).expanduser() if args.csv else default_csv_path(args.workspace)

    try:
        saved_at = groups_file(args.workspace)
        if args.group:
            groups = parse_groups(args.group)
            if args.save_groups:
                save_groups(saved_at, groups)
                log(SKILL, f"saved {len(groups)} group(s) as the default in {saved_at}", quiet=args.json_only)
        elif args.no_groups:
            groups = []
        else:
            groups = load_saved_groups(saved_at)
            if groups:
                log(SKILL, f"using the saved groups in {saved_at}", quiet=args.json_only)
        result = collect(args, csv_path, groups, quiet=args.json_only)
        if args.json:
            emit_json(result)
        else:
            print_callout(result, args.pipeline)
        return 0
    except BOSError as e:
        emit_error_and_exit(str(e), code=1)
    except KeyboardInterrupt:
        emit_error_and_exit("Cancelled", code=130)
    return 1


if __name__ == "__main__":
    sys.exit(main())


# =============================================================================
# JSON shape with --json
# =============================================================================
#
# {
#   "generated_at": "2026-12-06T01:00:00+00:00",
#   "window_days": 7,
#   "csv": "trustpager-work/inbox/inbox-emails.csv",
#   "saved": true,
#   "upgraded_from": null,       # the dated copy, when an older CSV was upgraded this run
#   "groups": [{"name": "Sales", "pipelines": ["Sales"]}],
#   "unknown_group_pipelines": [],
#   "headline": {"new_total": 3, "new_incoming": 2, "new_unread": 1,
#                "new_sent": 1, "threads_in_window": 2,
#                "by_group": {"Sales": 2, "Other": 1}},
#   "new_messages": [            # newest first, same fields as the CSV columns
#     {"message_id": "in:<id>", "date_local": "2026-12-05 09:12",
#      "direction": "incoming", "pipeline": "Sales (Quote Sent)", "group": "Sales",
#      "from": "Jordan Example <jordan@example.com>", "to": "hello@example.com",
#      "client": "Example Plumbing quote", "subject": "...", "body": "...",
#      "attachments": "photo.jpg", "unread": "UNREAD", "thread_id": "<id>",
#      "linked_contacts": "Jordan Example <jordan@example.com>",
#      "pulled_at": "2026-12-06 12:00"}
#   ]
# }
