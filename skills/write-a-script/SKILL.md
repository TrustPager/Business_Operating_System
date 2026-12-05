---
name: Write A Script
description: Turn any TrustPager job that takes more than one step into a small Python script that can be run again tomorrow, by chaining API calls through the shared engine. Use it whenever the same sequence would otherwise be done by hand twice, or when a job touches many records at once.
triggers:
  - write a script
  - make this repeatable
  - automate this for me
  - do this for every
  - do this every week
  - chain these together
  - turn this into a script
  - build me a tool
  - run this in bulk
function_slot: crm
requires_driver: trustpager
requires_credential: key
data_path: fetch_rest
status: active
---

# /write-a-script

A script beats doing the steps by hand when the job will happen again, touches
more than a handful of records, or has more than two steps. Scripts are the main
way work gets done here: check whether one already exists, and when you write a
new one, write it so the next person can run it too.

## Step 1: look for a script that already does it

1. Read `tools/README.md` (the table of tools by goal) and list `skills/` for a
   folder with a `fetch.py`.
2. If one is close, extend it with an option. Never write a second script for
   the same job.

## Step 2: find the calls

```
python ~/.claude/bos-run.py tool find-capability "<the goal in plain words>"
python ~/.claude/bos-run.py tool inspect-endpoint <resource>
```

The full API documentation is also on this computer: see the `look-it-up`
skill. Read the endpoint's file before using it, so field names are exact.

## Step 3: prove each call by hand

```
python ~/.claude/bos-run.py tool api GET contacts --limit 3
python ~/.claude/bos-run.py tool api POST tasks --body '{"title":"Call back"}' --confirm
```

Reads are free. A write needs `--confirm`. Prove every call the script will make
once by hand, on one record, before putting it in a loop.

## Step 4: write the script

Put it in `skills/<job-name>/fetch.py` (copy the shape of
`skills/check-my-inbox/fetch.py`). The rules:

1. Python standard library only.
2. Every call goes through the engine. Never build a web address, a login header
   or a retry loop yourself.

   ```python
   import sys
   from pathlib import Path
   sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "tools"))
   from trustpager_api import (
       ApprovalPending, BOSError, add_workspace_arg, api_delete, api_get, api_patch,
       api_post, api_put, bulk_apply, emit_error_and_exit, emit_json, fill_path,
       force_utf8_stdout, idempotent_post, paginate, parallel_get, resolve_path,
       use_workspace,
   )
   ```

3. `paginate(path, ...)` for every list, `parallel_get([...])` for several reads
   at once, `bulk_apply(fn, items)` for a write across many records. Paths come from
   `resolve_path(...)` (`ids=2` for a record inside a record); `fill_path(path, id, ...)` fills them.
4. Nothing fixed inside the script: no ids, no names, no folders. Everything the
   person might change is an option with a sensible default. Files it writes go
   under `./trustpager-work/<job-name>/` unless `--out` says otherwise.
5. Give it `add_workspace_arg(parser)` and call `use_workspace(args)` after
   parsing, so it works in any saved workspace.
6. A script that changes anything has two modes. By default it only shows what
   it would do. It writes only when run with `--confirm`.
7. Use `idempotent_post` for anything that must not happen twice (sending,
   creating, charging).
8. A write can come back as `ApprovalPending`. That means it is waiting for a
   person to approve it in TrustPager and has NOT happened. Print where to
   approve it and stop. Never send it again.
9. Print results with `emit_json` when `--json` is given, plain text otherwise.

## Step 5: test it, then keep it

1. Run it in show-only mode and read the output with the person.
2. Run it with `--confirm` on one record first, check the record in TrustPager,
   then run it on the rest.
3. Add a thin `SKILL.md` beside it saying when to use it and the one command to
   run, and a small `test-fixture.json` so it can be tested with no internet:
   `python ~/.claude/bos-run.py tool test-skill <job-name>`.
4. `python ~/.claude/bos-run.py tool lint-skill skills/<job-name>` must pass.

Every write the engine makes is recorded. `python ~/.claude/bos-run.py tool journal` shows what
was changed and when.
