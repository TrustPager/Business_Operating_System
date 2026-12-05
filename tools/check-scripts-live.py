#!/usr/bin/env python3
"""Run every workflow script against a real workspace, read only, and say which ones broke.

When to use:
- Nightly, against a test workspace, so a script that stops working is caught the day it breaks
  (an API field renamed, an endpoint changed, a bug in a new version of a script).
- After changing the shared engine, before telling anyone it is safe.

What it does:
- Finds every `skills/<name>/fetch.py`.
- Runs each one in a throwaway folder with TRUSTPAGER_READ_ONLY=1, so the engine refuses every
  write. Nothing in the workspace can change, whatever a script tries.
- A script passes when it exits 0 inside the time limit and prints something.
- Arguments per script come from `tests/live-args.json`. A value in curly brackets is looked up
  in the workspace first: {opportunity_id}, {contact_id}, {contact_name}, {automation_id}, {pipeline_name},
  {stage_name}.
  A script listed there with "skip" is not run, and the reason is printed. "time_limit" (seconds)
  gives a slow script longer than the usual 300.

Usage:
    python tools/check-scripts-live.py                 run them all
    python tools/check-scripts-live.py sweep-my-day    run one
    python tools/check-scripts-live.py --json          print the result as JSON
    python tools/check-scripts-live.py --workspace demo

Exit code 0 when every script passed, 1 when any failed.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from trustpager_api import (  # noqa: E402
    BOSError,
    add_workspace_arg,
    api_get,
    current_workspace,
    emit_error_and_exit,
    emit_json,
    force_utf8_stdout,
    get_api_key,
    resolve_path,
    use_workspace,
)

ROOT = Path(__file__).resolve().parent.parent
ARGS_FILE = ROOT / "tests" / "live-args.json"
TIME_LIMIT_SECONDS = 300


def _rows(payload: Any) -> list[dict]:
    data = payload.get("data") if isinstance(payload, dict) else payload
    return [r for r in data if isinstance(r, dict)] if isinstance(data, list) else []


def _lookups() -> dict[str, str]:
    """Real values from the workspace for the {placeholders} in live-args.json."""
    found: dict[str, str] = {}
    opps = _rows(api_get(resolve_path("opportunities"), limit=5))
    if opps:
        found["opportunity_id"] = str(opps[0].get("id") or "")
    contacts = _rows(api_get(resolve_path("contacts"), limit=5))
    for c in contacts:
        name = " ".join(x for x in (c.get("first_name"), c.get("last_name")) if x).strip()
        if name and c.get("id"):
            found["contact_name"] = name
            found["contact_id"] = str(c["id"])
            break
    for a in _rows(api_get(resolve_path("automations"), limit=5)):
        if a.get("id"):
            found["automation_id"] = str(a["id"])
            break
    for p in _rows(api_get(resolve_path("pipelines"), limit=20)):
        stages = p.get("stages") if isinstance(p.get("stages"), list) else []
        if p.get("name") and stages and isinstance(stages[0], dict) and stages[0].get("name"):
            found["pipeline_name"] = str(p["name"])
            found["stage_name"] = str(stages[0]["name"])
            break
    return found


def _fill(args: list[str], found: dict[str, str]) -> tuple[list[str], str | None]:
    out = []
    for a in args:
        for key, value in found.items():
            a = a.replace("{" + key + "}", value)
        if "{" in a and "}" in a:
            return [], f"no value in this workspace for {a}"
        out.append(a)
    return out, None


def run_one(name: str, args: list[str], env: dict[str, str], work: Path,
            limit: int = TIME_LIMIT_SECONDS) -> dict:
    started = time.time()
    try:
        r = subprocess.run([sys.executable, str(ROOT / "skills" / name / "fetch.py"), *args],
                           cwd=str(work), env=env, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", stdin=subprocess.DEVNULL, timeout=limit)
    except subprocess.TimeoutExpired:
        return {"script": name, "ok": False, "seconds": limit,
                "problem": f"still running after {limit} seconds"}
    seconds = round(time.time() - started, 1)
    if r.returncode != 0:
        tail = (r.stderr or r.stdout or "").strip().splitlines()[-6:]
        return {"script": name, "ok": False, "seconds": seconds,
                "problem": f"exit code {r.returncode}: " + " | ".join(t.strip()[:300] for t in tail)}
    if not (r.stdout or "").strip():
        return {"script": name, "ok": False, "seconds": seconds, "problem": "printed nothing"}
    return {"script": name, "ok": True, "seconds": seconds}


def main() -> None:
    force_utf8_stdout()
    ap = argparse.ArgumentParser(description="Run every workflow script against a real workspace, read only.")
    ap.add_argument("scripts", nargs="*", help="only these scripts (folder names under skills/)")
    ap.add_argument("--json", action="store_true", help="print the result as JSON")
    add_workspace_arg(ap)
    args = ap.parse_args()
    use_workspace(args)

    try:
        plan = json.loads(ARGS_FILE.read_text(encoding="utf-8")) if ARGS_FILE.exists() else {}
        key = get_api_key()
        found = _lookups()
    except (BOSError, json.JSONDecodeError, OSError) as e:
        emit_error_and_exit(f"Could not start the check: {e}")
        return

    names = sorted(p.parent.name for p in (ROOT / "skills").glob("*/fetch.py"))
    if args.scripts:
        unknown = [s for s in args.scripts if s not in names]
        if unknown:
            emit_error_and_exit(f"No script named: {', '.join(unknown)}")
            return
        names = [n for n in names if n in args.scripts]

    # The key goes to each script through its environment, never through its command line.
    env = dict(os.environ, TRUSTPAGER_API_KEY=key, TRUSTPAGER_READ_ONLY="1", PYTHONUTF8="1")
    env.pop("TRUSTPAGER_WORKSPACE", None)
    results: list[dict] = []
    with tempfile.TemporaryDirectory(prefix="bos-live-") as tmp:
        for name in names:
            entry = plan.get(name) or {}
            if entry.get("skip"):
                results.append({"script": name, "ok": None, "skipped": str(entry["skip"])})
                continue
            filled, missing = _fill([str(a) for a in entry.get("args", [])], found)
            if missing:
                results.append({"script": name, "ok": None, "skipped": missing})
                continue
            work = Path(tmp) / name
            work.mkdir()
            results.append(run_one(name, filled, env, work, int(entry.get("time_limit") or TIME_LIMIT_SECONDS)))

    failed = [r for r in results if r["ok"] is False]
    summary = {
        "workspace": current_workspace() or "main",
        "passed": sum(1 for r in results if r["ok"] is True),
        "failed": len(failed),
        "skipped": sum(1 for r in results if r["ok"] is None),
        "results": results,
    }
    if args.json:
        emit_json(summary)
    else:
        for r in results:
            if r["ok"] is True:
                print(f"PASS  {r['script']}  ({r['seconds']}s)")
            elif r["ok"] is False:
                print(f"FAIL  {r['script']}  {r['problem']}")
            else:
                print(f"SKIP  {r['script']}  {r['skipped']}")
        print(f"{summary['passed']} passed, {summary['failed']} failed, {summary['skipped']} skipped")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
