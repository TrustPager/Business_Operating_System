#!/usr/bin/env python3
"""Wire Nurture Sequence: keep a TrustPager Auto Sequence in step with a plain sequence file.

An Auto Sequence (older names: auto queue, event queue) is a timed series of
steps; each email step runs an automation whose email action holds the subject
and body. This script treats one small JSON file as the source of truth:

    {
      "sequence": "Enquiry follow-up",
      "email_type": "marketing",
      "steps": [
        {"name": "Day 0 welcome", "day": 0, "subject": "...", "body_file": "day-0.html"},
        {"name": "Day 2 first win", "day": 2, "subject": "...", "body_file": "day-2.html"},
        {"name": "Day 6 call", "day": 6, "keep": true}
      ]
    }

"day" (plus optional "hours" and "minutes") is counted from enrolment, not from
the step before. "keep": true marks a step that is not an email (a call task, a
text): only its timing and place are managed. "email_type" is marketing (the
default: unsubscribe footer, honours opt-outs), branded or gmail. Paths in
"body_file" are relative to the sequence file; "body" may hold the text inline. A body is
stored exactly as written: plain text (a blank line starts a paragraph) or HTML.

Sub-commands:
    list                      the workspace's Auto Sequences (read only)
    export <sequence>         write a live sequence out as a sequence file plus body files
    plan <file>               what sync would change (read only); writes lint-drafts.json
    sync <file> [--confirm]   create missing steps, update changed ones; extra live
                              steps are left alone unless --prune is added
    test <file> --test-to A   send a test copy of each email step to A (with --confirm)
    verify <file>             does what is live match the file? exit 1 when it does not

Nothing changes without --confirm. A new sequence is created switched OFF so it
emails nobody until a person switches it on. Nothing is ever enrolled.

Auth: TRUSTPAGER_API_KEY or ~/.claude/bos.json (see tools/trustpager_api.py).
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
import urllib.parse
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "tools"))
from trustpager_api import (  # noqa: E402
    ApprovalPending, BOSError, add_workspace_arg, api_delete, api_patch, emit_error_and_exit, emit_json,
    force_utf8_stdout, idempotent_post, log, now_utc, paginate, parallel_get,
    resolve_path, use_workspace,
)

SKILL = "wire-nurture-sequence"
UUID_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
EMAIL_RE = re.compile(r"^[^@\s,;]+@[^@\s,;]+\.[^@\s,;]+$")
EMAIL_TYPES = {"marketing": "send_marketing_email", "branded": "send_custom_email", "gmail": "send_gmail_email"}
BODY_KEY = {"send_marketing_email": "customMessage", "send_custom_email": "customMessage",
            "send_gmail_email": "body"}
PARK_OFFSET = 1000
MAX_TEST_ADDRESSES = 5
EXIT_NEEDS_CHOICE = 2
EXIT_DIFFERS = 1


# =============================================================================
# Helpers
# =============================================================================


def _rows(payload: Any) -> list[dict[str, Any]]:
    data = payload.get("data") if isinstance(payload, dict) else payload
    return [r for r in data if isinstance(r, dict)] if isinstance(data, list) else []


def _obj(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict):
        return {}
    if "data" in payload:
        return payload["data"] if isinstance(payload["data"], dict) else {}
    return payload


def _fill(template: str, *values: str) -> str:
    """Put ids into the ':param' slots of a catalog path, in order."""
    for value in values:
        template = re.sub(r":[A-Za-z_]+", urllib.parse.quote(str(value), safe=""), template, count=1)
    return template


def _norm(text: Any) -> str:
    return str(text or "").replace("\r\n", "\n").strip()


def _key(text: Any) -> str:
    return " ".join(str(text or "").split()).lower()


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-") or "sequence"


def _get(path: str, **params: Any) -> dict[str, Any]:
    result = parallel_get([(path, params)])[path]
    if isinstance(result, dict) and result.get("error"):
        raise BOSError(result["error"])
    return result


def resolve_paths() -> dict[str, str]:
    return {
        "sequences": resolve_path("auto-sequences"),
        "sequence": resolve_path("auto-sequences", action="get"),
        "create_sequence": resolve_path("auto-sequences", "POST", "create"),
        "add_step": resolve_path("auto-sequences", "POST", "get", path_contains="steps"),
        "step": resolve_path("auto-sequences", "PATCH", "get", path_contains="steps", ids=2),
        "delete_step": resolve_path("auto-sequences", "DELETE", "get", path_contains="steps", ids=2),
        "automation": resolve_path("automations", action="get"),
        "create_automation": resolve_path("automations", "POST", "create"),
        "action": resolve_path("automations", "PATCH", "get", path_contains="actions", ids=2),
        "send": resolve_path("email", "POST", "create", path_contains="send"),
    }


def body_html(text: str) -> str:
    """HTML stays as written; plain text becomes paragraphs (blank line = new paragraph)."""
    if re.search(r"<(p|div|br|table|a|ul|ol|h[1-6]|html)\b", text, flags=re.I):
        return text
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text.strip()) if p.strip()]
    return "".join("<p>" + html.escape(p).replace("\n", "<br>") + "</p>" for p in paragraphs)


# =============================================================================
# The sequence file
# =============================================================================


def _body_path(file: Path, body_file: Any, i: int) -> Path:
    """A body file must sit inside the sequence file's own folder: a shared file can never point at
    other files on this computer (such as the key file) and have them read into an email."""
    raw = str(body_file)
    if Path(raw).is_absolute() or raw.startswith(("/", "\\")) or re.match(r"^[A-Za-z]:", raw):
        raise BOSError(f"Step {i}: body_file '{raw}' is an absolute path. Use a file next to the sequence "
                       f"file, such as 'day-0.html'. Nothing was written or sent.")
    folder = file.parent.resolve()
    resolved = (folder / raw).resolve()
    if not resolved.is_relative_to(folder):
        raise BOSError(f"Step {i}: body_file '{raw}' points outside the sequence file's folder ({folder}). "
                       f"Keep body files next to the sequence file. Nothing was written or sent.")
    return resolved


def load_file(path: str) -> dict[str, Any]:
    file = Path(path)
    try:
        spec = json.loads(file.read_text(encoding="utf-8"))
    except OSError as e:
        raise BOSError(f"Could not read the sequence file '{path}': {e}") from None
    except ValueError as e:
        raise BOSError(f"The sequence file '{path}' is not valid JSON: {e}") from None
    if not isinstance(spec, dict) or not isinstance(spec.get("steps"), list) or not spec["steps"]:
        raise BOSError("The sequence file needs a \"steps\" list with at least one step.")
    email_type = str(spec.get("email_type") or "marketing").lower()
    if email_type not in EMAIL_TYPES:
        raise BOSError(f"email_type must be one of {', '.join(EMAIL_TYPES)}, not '{email_type}'.")
    if not (spec.get("sequence") or spec.get("sequence_id")):
        raise BOSError("The sequence file needs \"sequence\" (its name) or \"sequence_id\".")
    steps, names, last_total = [], set(), -1
    for i, raw in enumerate(spec["steps"], 1):
        if not isinstance(raw, dict):
            raise BOSError(f"Step {i} is not an object.")
        keep = bool(raw.get("keep"))
        try:
            day, hours, minutes = (int(raw.get(k) or 0) for k in ("day", "hours", "minutes"))
        except (TypeError, ValueError):
            raise BOSError(f"Step {i}: day, hours and minutes must be whole numbers.") from None
        if min(day, hours, minutes) < 0:
            raise BOSError(f"Step {i}: day, hours and minutes cannot be negative.")
        total = day * 1440 + hours * 60 + minutes
        if total <= last_total:
            raise BOSError(f"Step {i} ('{raw.get('name') or raw.get('subject')}') runs at the same time as "
                           f"or before the step above it. Times count from enrolment (Day 0, 2, 4), so each "
                           f"step must be later than the one before; two steps at one time block enrolment.")
        last_total = total
        subject, body, body_path = _norm(raw.get("subject")), raw.get("body"), None
        if not keep:
            if not subject:
                raise BOSError(f"Step {i} has no subject.")
            if raw.get("body_file"):
                body_path = _body_path(file, raw["body_file"], i)
                try:
                    body = body_path.read_text(encoding="utf-8")
                except OSError as e:
                    raise BOSError(f"Step {i}: could not read body_file '{raw['body_file']}': {e}") from None
            if not _norm(body):
                raise BOSError(f"Step {i} ('{subject}') has no body: give body_file or body.")
        name = _norm(raw.get("name")) or (f"Day {day}: {subject}" if subject else f"Step {i}")
        if _key(name) in names:
            raise BOSError(f"Two steps are named '{name}'. Step names must be different.")
        names.add(_key(name))
        steps.append({"index": i, "name": name, "day": day, "hours": hours, "minutes": minutes,
                      "total": total, "keep": keep, "subject": subject,
                      "body_source": (str(body_path) if body_path else ("inline" if not keep else None)),
                      "body": (body_html(_norm(body)) if email_type == "gmail" else _norm(body)) if not keep else None,
                      "active": raw.get("active", True) is not False})
    return {"sequence": _norm(spec.get("sequence")), "sequence_id": spec.get("sequence_id"),
            "description": spec.get("description"), "email_type": email_type,
            "email_config_id": spec.get("email_config_id"), "bcc": spec.get("bcc"),
            "settings": spec.get("settings") if isinstance(spec.get("settings"), dict) else {},
            "steps": steps, "file": str(file.resolve())}


# =============================================================================
# The live sequence
# =============================================================================


def find_sequence(paths: dict[str, str], ref: str | None, name: str | None) -> dict[str, Any] | None:
    """The live sequence by id or exact name; None when no sequence has that name."""
    if ref and UUID_RE.match(ref):
        return _obj(_get(_fill(paths["sequence"], ref)))
    wanted = _key(ref or name)
    matches = [q for q in paginate(paths["sequences"], limit=100) if _key(q.get("name")) == wanted]
    if len(matches) > 1:
        for q in matches:
            print(f"  {q.get('id')}  {q.get('name')}  [{'on' if q.get('is_active') else 'off'}]")
        emit_error_and_exit(f"{len(matches)} sequences are named '{ref or name}'. Put the right id in "
                            f"\"sequence_id\" or pass --sequence <id>.", code=EXIT_NEEDS_CHOICE)
    return _obj(_get(_fill(paths["sequence"], matches[0]["id"]))) if matches else None


def email_action(automation: dict[str, Any]) -> dict[str, Any] | None:
    for action in automation.get("automations_actions") or []:
        if action.get("action_type") in BODY_KEY:
            return action
    return None


def read_live(paths: dict[str, str], seq: dict[str, Any]) -> list[dict[str, Any]]:
    raw = seq.get("automation_event_queue_steps") or seq.get("steps") or []
    steps = sorted([s for s in raw if isinstance(s, dict)], key=lambda s: (s.get("step_order") or 0))
    calls = [(_fill(paths["automation"], s["automation_id"]), {}) for s in steps if s.get("automation_id")]
    autos = parallel_get(calls) if calls else {}
    live = []
    for s in steps:
        auto = _obj(autos.get(_fill(paths["automation"], s.get("automation_id") or ""), {}))
        action = email_action(auto)
        config = (action or {}).get("config") or {}
        live.append({
            "step_id": s.get("id"), "automation_id": s.get("automation_id"), "order": s.get("step_order"),
            "name": _norm(s.get("description")) or _norm(auto.get("name")),
            "automation_name": auto.get("name"), "description": s.get("description"),
            "day": int(s.get("delay_days") or 0), "hours": int(s.get("delay_hours") or 0),
            "minutes": int(s.get("delay_minutes") or 0),
            "total": int(s.get("delay_days") or 0) * 1440 + int(s.get("delay_hours") or 0) * 60
            + int(s.get("delay_minutes") or 0),
            "active": s.get("is_active") is not False,
            "action_id": (action or {}).get("id"), "action_type": (action or {}).get("action_type"),
            "config": config, "subject": _norm(config.get("subject")),
            "body": _norm(config.get(BODY_KEY.get((action or {}).get("action_type"), ""), "")),
            "readable": bool(auto),
        })
    return live


# =============================================================================
# Comparing the file with what is live
# =============================================================================


def match_steps(spec: dict[str, Any], live: list[dict[str, Any]]) -> list[tuple[dict[str, Any], dict[str, Any] | None]]:
    free = list(live)
    pairs = []
    prefix = _key(spec["sequence"]) + ": " if spec["sequence"] else ""

    def take(test: Any) -> dict[str, Any] | None:
        hit = next((row for row in free if test(row)), None)
        if hit:
            free.remove(hit)
        return hit

    for step in spec["steps"]:
        wanted = _key(step["name"])
        hit = (take(lambda r: _key(r["description"]) == wanted)
               or take(lambda r: _key(r["automation_name"]) in (wanted, prefix + wanted))
               or (take(lambda r: r["subject"] and _key(r["subject"]) == _key(step["subject"]))
                   if not step["keep"] else None))
        pairs.append((step, hit))
    return pairs


def make_plan(spec: dict[str, Any], seq: dict[str, Any] | None, live: list[dict[str, Any]]) -> dict[str, Any]:
    pairs = match_steps(spec, live)
    matched_ids = {row["step_id"] for _, row in pairs if row}
    extras = [row for row in live if row["step_id"] not in matched_ids]
    action_type = EMAIL_TYPES[spec["email_type"]]
    items, notes = [], []
    for position, (step, row) in enumerate(pairs, 1):
        item: dict[str, Any] = {"position": position, "name": step["name"], "when": _when_label(step),
                                "kind": "keep" if step["keep"] else "email",
                                "body_source": step.get("body_source")}
        if not row:
            if step["keep"]:
                raise BOSError(f"Step '{step['name']}' is marked keep, but no live step has that name. "
                               f"Export the live sequence to see its step names.")
            item.update({"action": "create", "subject": step["subject"]})
        else:
            changes = []
            if (row["day"], row["hours"], row["minutes"]) != (step["day"], step["hours"], step["minutes"]):
                changes.append(f"timing {_when_label(row)} -> {_when_label(step)}")
            if row["order"] != position:
                changes.append(f"position {row['order']} -> {position}")
            if _norm(row["description"]) != step["name"]:
                changes.append("step name")
            if row["active"] != step["active"]:
                changes.append("switch " + ("on" if step["active"] else "off"))
            if not step["keep"]:
                if not row["action_id"]:
                    raise BOSError(f"Live step '{row['name']}' has no email action, so the file cannot set "
                                   f"its email. Mark it \"keep\": true in the file, or remove it.")
                if row["subject"] != step["subject"]:
                    changes.append("subject")
                if row["body"] != _norm(step["body"]):
                    changes.append("body")
                if row["action_type"] != action_type:
                    notes.append(f"'{step['name']}' sends with {row['action_type']}, the file says "
                                 f"{spec['email_type']}. Its email type was left as it is.")
            item.update({"action": "update" if changes else "same", "changes": changes,
                         "step_id": row["step_id"], "automation_id": row["automation_id"]})
        items.append(item)
    file_times = {s["total"] for s in spec["steps"]}
    for row in extras:
        if row["active"] and row["total"] in file_times:
            notes.append(f"Extra live step '{row['name']}' runs at the same time as a step in the file. "
                         f"Two steps at one time block enrolment: remove it with --prune, or change it.")
    return {
        "sequence": {"id": (seq or {}).get("id"), "name": (seq or {}).get("name") or spec["sequence"],
                     "exists": bool(seq), "on": bool((seq or {}).get("is_active"))},
        "steps": items, "pairs": pairs,
        "extras": [{"name": r["name"], "when": _when_label(r), "active": r["active"], "step_id": r["step_id"],
                    "order": r["order"], "subject": r["subject"]} for r in extras],
        "notes": notes,
        "counts": {k: sum(1 for i in items if i["action"] == k) for k in ("create", "update", "same")},
    }


def _when_label(row: dict[str, Any]) -> str:
    label = f"Day {row['day']}"
    if row.get("hours") or row.get("minutes"):
        label += f" +{row.get('hours') or 0}h{row.get('minutes') or 0:02d}m"
    return label


def public_plan(plan: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in plan.items() if k != "pairs"}


# =============================================================================
# Writing
# =============================================================================


class Stop(Exception):
    """A write went to the approval queue; later writes depend on it."""


def _write(fn: Any, path: str, body: dict[str, Any] | None, log_lines: list[str], label: str) -> dict[str, Any]:
    result = fn(path, body=body)
    if isinstance(result, ApprovalPending):
        log_lines.append(f"{label}: waiting for approval ({result.approval_id}) at {result.approval_url}")
        raise Stop(label)
    log_lines.append(label)
    return _obj(result) if isinstance(result, dict) else {}


def email_config(spec: dict[str, Any], step: dict[str, Any], base: dict[str, Any] | None = None) -> dict[str, Any]:
    action_type = (base or {}).get("_type") or EMAIL_TYPES[spec["email_type"]]
    config = {k: v for k, v in (base or {}).items() if k != "_type"}
    config["subject"] = step["subject"]
    config[BODY_KEY[action_type]] = step["body"]
    config.setdefault("recipient_target", "contact")
    if action_type == "send_gmail_email":
        config.setdefault("sender_mode", "company")
    else:
        config.setdefault("use_contact_email", True)
    if spec.get("email_config_id") and action_type == "send_gmail_email":
        config.setdefault("email_config_id", spec["email_config_id"])
    if spec.get("bcc"):
        config.setdefault("bcc", spec["bcc"])
    return config


def apply_plan(paths: dict[str, str], spec: dict[str, Any], plan: dict[str, Any],
               seq: dict[str, Any] | None, prune: bool, quiet: bool) -> dict[str, Any]:
    done: list[str] = []
    try:
        if not seq:
            settings = {k: v for k, v in spec["settings"].items()
                        if k in ("respect_business_hours", "count_business_days", "send_window", "min_send_gap",
                                 "allow_lost_opportunities")}
            created = _write(idempotent_post, paths["create_sequence"],
                             {"name": spec["sequence"], "description": spec.get("description") or "",
                              "is_active": False, **settings}, done,
                             f"created the sequence '{spec['sequence']}' (switched off)")
            seq = {"id": created.get("id"), "name": spec["sequence"]}
            if not seq["id"]:
                raise BOSError("The new sequence came back without an id.")
        seq_id = seq["id"]
        pairs = plan["pairs"]

        # 1. Email content on existing steps.
        for step, row in pairs:
            if row and not step["keep"] and (row["subject"] != step["subject"] or row["body"] != _norm(step["body"])):
                config = email_config(spec, step, {**row["config"], "_type": row["action_type"]})
                _write(api_patch, _fill(paths["action"], row["automation_id"], row["action_id"]),
                       {"config": config}, done, f"updated the email of '{step['name']}'")

        # 2. Automations for new steps.
        new_automation: dict[int, str] = {}
        for step, row in pairs:
            if row:
                continue
            action_type = EMAIL_TYPES[spec["email_type"]]
            made = _write(idempotent_post, paths["create_automation"], {
                "name": f"{seq.get('name') or spec['sequence']}: {step['name']}",
                "description": f"Runs as a step of the {seq.get('name') or spec['sequence']} Auto Sequence.",
                "trigger_type": "event_queue_step", "enabled": True,
                "actions": [{"action_type": action_type, "config": email_config(spec, step)}],
            }, done, f"created the email automation for '{step['name']}'")
            if not made.get("id"):
                raise BOSError(f"The automation for '{step['name']}' came back without an id.")
            new_automation[step["index"]] = made["id"]

        # 3. Order. Park every live step out of the way first when any position changes.
        extras = plan["extras"]
        new_positions = {pos for pos, (_s, row) in enumerate(pairs, 1) if not row}
        taken = {row["order"] for _s, row in pairs if row} | {e["order"] for e in extras}
        reorder = (any(row and row["order"] != pos for pos, (_s, row) in enumerate(pairs, 1))
                   or bool(new_positions & taken))
        live_rows = [row for _s, row in pairs if row] + extras
        if reorder:
            for n, row in enumerate(live_rows, 1):
                _write(api_patch, _fill(paths["step"], seq_id, row["step_id"]),
                       {"step_order": PARK_OFFSET + n}, [], "parked")
            done.append(f"moved {len(live_rows)} live steps aside to renumber them")

        # 4. Existing steps: timing, name, position, on or off.
        for pos, (step, row) in enumerate(pairs, 1):
            if not row:
                continue
            body: dict[str, Any] = {}
            if (row["day"], row["hours"], row["minutes"]) != (step["day"], step["hours"], step["minutes"]):
                body.update({"delay_days": step["day"], "delay_hours": step["hours"], "delay_minutes": step["minutes"]})
            if reorder or row["order"] != pos:
                body["step_order"] = pos
            if _norm(row["description"]) != step["name"]:
                body["description"] = step["name"]
            if row["active"] != step["active"]:
                body["is_active"] = step["active"]
            if body:
                _write(api_patch, _fill(paths["step"], seq_id, row["step_id"]), body, done,
                       f"updated step {pos} '{step['name']}' ({', '.join(sorted(body))})")

        # 5. New steps.
        for pos, (step, row) in enumerate(pairs, 1):
            if row:
                continue
            _write(idempotent_post, _fill(paths["add_step"], seq_id), {
                "automation_id": new_automation[step["index"]], "step_order": pos,
                "delay_days": step["day"], "delay_hours": step["hours"], "delay_minutes": step["minutes"],
                "description": step["name"], "is_active": step["active"],
            }, done, f"added step {pos} '{step['name']}' ({_when_label(step)})")

        # 6. Extra live steps.
        for n, extra in enumerate(extras, len(pairs) + 1):
            if prune:
                _write(api_delete, _fill(paths["delete_step"], seq_id, extra["step_id"]), None, done,
                       f"deleted the extra step '{extra['name']}'")
            elif reorder:
                _write(api_patch, _fill(paths["step"], seq_id, extra["step_id"]), {"step_order": n}, done,
                       f"kept the extra step '{extra['name']}' at position {n}")
        return {"status": "synced", "sequence_id": seq_id, "done": done}
    except Stop:
        return {"status": "waiting_for_approval", "sequence_id": (seq or {}).get("id"), "done": done,
                "message": "A change went to the approval queue and later changes depend on it. Approve it, "
                           "then run sync again: it carries on from where the workspace is."}


# =============================================================================
# Sub-commands
# =============================================================================


def cmd_list(paths: dict[str, str], args: argparse.Namespace) -> dict[str, Any]:
    rows = list(paginate(paths["sequences"], limit=100))
    return {"sequences": [{"id": q.get("id"), "name": q.get("name"), "on": bool(q.get("is_active")),
                           "description": q.get("description")} for q in rows]}


def _body_name(n: int, body: str) -> str:
    return f"step-{n:02d}." + ("html" if re.search(r"<[a-zA-Z][^>]*>", body or "") else "txt")


def cmd_export(paths: dict[str, str], args: argparse.Namespace) -> dict[str, Any]:
    seq = find_sequence(paths, args.sequence_ref, None)
    if not seq:
        raise BOSError(f"No sequence named '{args.sequence_ref}'. Run 'list' to see them.")
    live = read_live(paths, seq)
    types = {row["action_type"] for row in live if row["action_type"]}
    email_type = next((k for k, v in EMAIL_TYPES.items() if v in types and len(types) == 1), "marketing")
    folder = Path(args.out) if args.out else Path.cwd() / "trustpager-work" / SKILL / slugify(seq.get("name") or "")
    steps = []
    for n, row in enumerate(live, 1):
        entry: dict[str, Any] = {"name": row["name"], "day": row["day"]}
        if row["hours"]:
            entry["hours"] = row["hours"]
        if row["minutes"]:
            entry["minutes"] = row["minutes"]
        if not row["active"]:
            entry["active"] = False
        if row["action_id"]:
            entry["subject"] = row["subject"]
            if args.as_json:
                entry["body"] = row["body"]
            else:
                entry["body_file"] = _body_name(n, row["body"])
        else:
            entry["keep"] = True
        steps.append(entry)
    spec = {"sequence": seq.get("name"), "sequence_id": seq.get("id"), "email_type": email_type, "steps": steps}
    if args.as_json:
        return {"status": "exported", "file": spec}
    try:
        folder.mkdir(parents=True, exist_ok=True)
        for n, row in enumerate(live, 1):
            if row["action_id"]:
                (folder / _body_name(n, row["body"])).write_text(row["body"] + "\n", encoding="utf-8")
        (folder / "sequence.json").write_text(json.dumps(spec, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    except OSError as e:
        raise BOSError(f"Could not write to {folder}: {e}") from None
    return {"status": "exported", "sequence": seq.get("name"), "on": bool(seq.get("is_active")),
            "steps": len(steps), "file": str((folder / "sequence.json").resolve()),
            "mixed_email_types": sorted(types) if len(types) > 1 else []}


def _load(paths: dict[str, str], args: argparse.Namespace) -> tuple[dict[str, Any], dict[str, Any] | None, list]:
    spec = load_file(args.file)
    seq = find_sequence(paths, args.sequence or spec.get("sequence_id"), spec["sequence"])
    live = read_live(paths, seq) if seq else []
    if seq and not spec["sequence"]:
        spec["sequence"] = seq.get("name") or ""
    return spec, seq, live


def cmd_plan(paths: dict[str, str], args: argparse.Namespace) -> dict[str, Any]:
    spec, seq, live = _load(paths, args)
    plan = make_plan(spec, seq, live)
    out = public_plan(plan)
    drafts = [{"label": f"{s['name']} ({_when_label(s)})", "subject": s["subject"], "body": body_html(s["body"])}
              for s in spec["steps"] if not s["keep"]]
    if not args.as_json:
        folder = Path(args.out) if args.out else Path.cwd() / "trustpager-work" / SKILL / slugify(spec["sequence"])
        try:
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "lint-drafts.json").write_text(json.dumps(drafts, indent=2, ensure_ascii=False), encoding="utf-8")
            out["lint_drafts"] = str((folder / "lint-drafts.json").resolve())
        except OSError:
            pass
    out["status"] = "show_only"
    return out


def cmd_sync(paths: dict[str, str], args: argparse.Namespace) -> dict[str, Any]:
    spec, seq, live = _load(paths, args)
    plan = make_plan(spec, seq, live)
    out = public_plan(plan)
    nothing = (seq and plan["counts"]["create"] == 0 and plan["counts"]["update"] == 0
               and not (args.prune and plan["extras"]))
    if nothing:
        running = [e["name"] for e in plan["extras"] if e["active"]]
        return {**out, "status": "in_step", "message": "The workspace already matches the file."
                + (f" Extra live steps still run: {', '.join(running)}. Add --prune --confirm to remove them."
                   if running else "")}
    if not args.confirm:
        return {**out, "status": "show_only",
                "next": "Run again with --confirm to make these changes"
                        + (" (extra live steps are left alone; add --prune to remove them)." if plan["extras"] and not args.prune else ".")}
    log(SKILL, f"syncing '{spec['sequence']}'...", quiet=args.quiet)
    result = apply_plan(paths, spec, plan, seq, args.prune, args.quiet)
    if result["status"] == "synced":
        fresh = _obj(_get(_fill(paths["sequence"], result["sequence_id"])))
        check = make_plan(spec, fresh, read_live(paths, fresh))
        running = [e["name"] for e in check["extras"] if e["active"]]
        result["verified"] = check["counts"]["create"] == 0 and check["counts"]["update"] == 0 and not running
        result["sequence_on"] = bool(fresh.get("is_active"))
        if running:
            result["message"] = (f"Extra live steps not in the file still run: {', '.join(running)}. "
                                 f"Add --prune --confirm to remove them.")
        if not result["verified"]:
            result["still_different"] = [i for i in check["steps"] if i["action"] != "same"]
    return {**out, **result}


def cmd_verify(paths: dict[str, str], args: argparse.Namespace) -> dict[str, Any]:
    spec, seq, live = _load(paths, args)
    if not seq:
        return {"status": "differs", "matches": False, "message": f"No live sequence named '{spec['sequence']}'."}
    plan = make_plan(spec, seq, live)
    differs = [i for i in plan["steps"] if i["action"] != "same"]
    extras_on = [e for e in plan["extras"] if e["active"]]
    matches = not differs and not extras_on
    return {"status": "matches" if matches else "differs", "matches": matches,
            "sequence": plan["sequence"], "different_steps": differs, "extra_live_steps": plan["extras"],
            "notes": plan["notes"]}


def cmd_test(paths: dict[str, str], args: argparse.Namespace) -> dict[str, Any]:
    addresses = []
    for value in args.test_to or []:
        addresses += [a.strip() for a in re.split(r"[,;]", value) if a.strip()]
    if not addresses or len(addresses) > MAX_TEST_ADDRESSES:
        raise BOSError(f"Give 1 to {MAX_TEST_ADDRESSES} test addresses with --test-to.")
    bad = [a for a in addresses if not EMAIL_RE.match(a)]
    if bad:
        raise BOSError(f"Not a valid email address: {', '.join(bad)}")
    spec, seq, live = _load(paths, args)
    pairs = match_steps(spec, live)
    chosen = []
    for step, row in pairs:
        if step["keep"]:
            continue
        if args.step and _key(args.step) not in (_key(step["name"]), str(step["index"])):
            continue
        if args.from_file or not row:
            source, subject, body, kind = "file", step["subject"], step["body"], EMAIL_TYPES[spec["email_type"]]
        else:
            source, subject, body, kind = "live", row["subject"], row["body"], row["action_type"]
        chosen.append({"name": step["name"], "source": source, "subject": subject, "body": body_html(body),
                       "raw": kind == "send_gmail_email",
                       "differs_from_file": bool(row) and source == "live"
                       and (row["subject"] != step["subject"] or row["body"] != _norm(step["body"]))})
    if not chosen:
        raise BOSError("No email step matched." + (f" Check --step '{args.step}'." if args.step else ""))
    summary = [{k: c[k] for k in ("name", "source", "subject", "differs_from_file")} for c in chosen]
    if not args.confirm:
        return {"status": "show_only", "test_to": addresses, "emails": summary,
                "next": f"Run again with --confirm to send {len(chosen) * len(addresses)} test email(s)."}
    sent = []
    for c in chosen:
        for address in addresses:
            body = {"to_email": address, "subject": f"[Test] {c['subject']}", "html_body": c["body"]}
            if c["raw"]:
                body["raw_html"] = True
            key = None if not args.again else f"bos-test-{now_utc().timestamp()}-{len(sent)}"
            result = idempotent_post(paths["send"], body=body, idempotency_key=key)
            sent.append({"name": c["name"], "to": address,
                         "result": "waiting for approval" if isinstance(result, ApprovalPending) else "sent"})
    return {"status": "tests_sent", "emails": summary, "sent": sent,
            "note": "Merge fields such as {{contact.first_name}} show as written in a test copy."}


# =============================================================================
# Printing and the command line
# =============================================================================


def print_result(command: str, r: dict[str, Any]) -> None:
    if command == "list":
        for q in r["sequences"]:
            print(f"  {q['id']}  {q['name']}  [{'on' if q['on'] else 'off'}]")
        print(f"{len(r['sequences'])} sequences.")
        return
    if command == "export":
        print(f"EXPORTED '{r.get('sequence')}' ({r.get('steps')} steps, sequence {'on' if r.get('on') else 'off'}).")
        print(f"  File: {r.get('file')}")
        if r.get("mixed_email_types"):
            print(f"  NOTE: its steps use different email types: {', '.join(r['mixed_email_types'])}.")
        return
    if command == "test":
        print("TEST EMAILS" + (" SENT:" if r["status"] == "tests_sent" else " (show only, nothing sent):"))
        for e in r["emails"]:
            flag = "  (live differs from the file: sync first, or use --from-file)" if e["differs_from_file"] else ""
            print(f"  {e['name']}: '{e['subject']}' from the {e['source']} version{flag}")
        for s in r.get("sent", []):
            print(f"    -> {s['name']} to {s['to']}: {s['result']}")
        print(r.get("next") or r.get("note", ""))
        return
    seq = r.get("sequence") or {}
    title = {"show_only": "PLAN (show only, nothing changed):", "in_step": "IN STEP:", "synced": "SYNCED:",
             "waiting_for_approval": "STOPPED, WAITING FOR APPROVAL:", "matches": "MATCHES:",
             "differs": "DIFFERS:"}.get(r["status"], r["status"].upper() + ":")
    print(title)
    if isinstance(seq, dict) and seq:
        state = ("on" if seq.get("on") else "off") if seq.get("exists") else "does not exist yet, will be created switched off"
        print(f"  Sequence: {seq.get('name')} ({state})")
    for item in r.get("steps") or r.get("different_steps") or []:
        detail = ", ".join(item.get("changes") or []) or item.get("subject") or ""
        print(f"  {item['position']:>2}. {item['when']:<14} {item['action'].upper():<7} {item['name']}"
              + (f"  [{detail}]" if detail and item["action"] != "same" else ""))
        if item.get("body_source"):
            print(f"        body from: {item['body_source']}")
    for extra in r.get("extras") or r.get("extra_live_steps") or []:
        print(f"      EXTRA   {extra['when']:<14} {extra['name']} ({'on' if extra['active'] else 'off'}): "
              f"in the workspace, not in the file")
    for line in r.get("done") or []:
        print(f"  done: {line}")
    for note in r.get("notes") or []:
        print(f"  NOTE: {note}")
    for key in ("message", "lint_drafts"):
        if r.get(key):
            print(f"  {'Lint the file with: python ~/.claude/bos-run.py tool lint-sequence --drafts ' if key == 'lint_drafts' else ''}{r[key]}")
    if "verified" in r:
        print("  Verified: the workspace now matches the file." if r["verified"]
              else "  NOT verified: the workspace still differs from the file (see above, or run plan).")
        if r.get("sequence_on") is False:
            print("  The sequence is switched OFF: nobody is emailed until it is switched on in the app.")
    if r.get("next"):
        print(r["next"])


def main() -> int:
    parser = argparse.ArgumentParser(description="Keep an Auto Sequence in step with a sequence file.")
    parser.add_argument("--json", action="store_true", help="Print JSON.")
    parser.add_argument("--json-only", action="store_true", help="Print JSON, no progress messages.")
    add_workspace_arg(parser)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="Print JSON.")
    common.add_argument("--json-only", action="store_true", default=argparse.SUPPRESS,
                        help="Print JSON, no progress messages.")
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("list", parents=[common], help="List the workspace's Auto Sequences.")
    p = sub.add_parser("export", parents=[common], help="Write a live sequence out as a sequence file.")
    p.add_argument("sequence_ref", help="Sequence id or exact name.")
    p.add_argument("--out", help="Folder (default ./trustpager-work/wire-nurture-sequence/<name>/).")
    for name, text in (("plan", "Show what sync would change."), ("sync", "Make the workspace match the file."),
                       ("verify", "Check the workspace matches the file."), ("test", "Send a test of each email step.")):
        p = sub.add_parser(name, parents=[common], help=text)
        p.add_argument("file", help="The sequence file (JSON).")
        p.add_argument("--sequence", help="The live sequence id or name, when it differs from the file's.")
        if name == "plan":
            p.add_argument("--out", help="Folder for lint-drafts.json.")
        if name in ("sync", "test"):
            p.add_argument("--confirm", action="store_true", help="Do it. Without it nothing changes.")
        if name == "sync":
            p.add_argument("--prune", action="store_true",
                           help="With --confirm, also remove live steps that are not in the file.")
        if name == "test":
            p.add_argument("--test-to", action="append", help="Address for the test copies (repeatable, up to 5).")
            p.add_argument("--step", help="Only this step (its name or its number in the file).")
            p.add_argument("--from-file", action="store_true", help="Test the file's version, not the live one.")
            p.add_argument("--again", action="store_true", help="Send the same tests again.")
    args = parser.parse_args()
    use_workspace(args)
    force_utf8_stdout()
    if not args.command:          # no step named: the read-only overview
        args.command = "list"
    args.as_json = bool(getattr(args, "json", False) or getattr(args, "json_only", False))
    args.quiet = bool(getattr(args, "json_only", False))
    for attr in ("confirm", "prune", "out", "sequence"):
        if not hasattr(args, attr):
            setattr(args, attr, None)
    handlers = {"list": cmd_list, "export": cmd_export, "plan": cmd_plan, "sync": cmd_sync,
                "verify": cmd_verify, "test": cmd_test}
    try:
        result = handlers[args.command](resolve_paths(), args)
    except BOSError as e:
        emit_error_and_exit(str(e), code=1)
    except KeyboardInterrupt:
        emit_error_and_exit("Cancelled", code=130)
    if args.as_json:
        emit_json(result)
    else:
        print_result(args.command, result)
    return EXIT_DIFFERS if result.get("status") == "differs" else 0


if __name__ == "__main__":
    sys.exit(main())
