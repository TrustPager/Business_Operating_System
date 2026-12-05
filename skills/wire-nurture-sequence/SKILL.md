---
name: Wire Nurture Sequence
description: Build or update an automated email sequence (an Auto Sequence, once called an auto queue) from one plain sequence file. One script shows what would change, syncs the file into the workspace (creates missing steps, updates changed ones, never deletes unasked), sends a test of each email and checks that what is live matches the file.
triggers:
  - wire the nurture sequence
  - build a nurture sequence
  - set up an email sequence
  - push the drafts into the auto sequence
  - sync the sequence file
  - send me a test of each sequence email
  - check the live sequence matches the file
function_slot: comms
requires_driver: trustpager
requires_credential: mcp
data_path: mcp_tools
status: active
---

# Wire Nurture Sequence

The copy comes from `design-nurture-sequence` (or the person). This skill puts it
live and keeps it in step. Run every step with
`python ~/.claude/bos-run.py wire-nurture-sequence <step> ...`. Nothing changes
without `--confirm`, and nobody is ever enrolled by it.

## Step 1: the sequence file

To change a live sequence, start from what is live:

```bash
python ~/.claude/bos-run.py wire-nurture-sequence list
python ~/.claude/bos-run.py wire-nurture-sequence export "<sequence name or id>"
```

`export` writes `sequence.json` plus one body file per email under
`./trustpager-work/wire-nurture-sequence/<name>/` (`--out` to choose). For a new
sequence, write the file yourself from the approved drafts:

```json
{"sequence": "New enquiry follow-up", "email_type": "marketing",
 "steps": [
   {"name": "Day 0 thanks", "day": 0, "subject": "Thanks for getting in touch", "body_file": "day-0.txt"},
   {"name": "Day 2 still keen", "day": 2, "subject": "Still keen to talk?", "body_file": "day-2.txt"},
   {"name": "Day 5 call them", "day": 5, "keep": true}]}
```

- `day` (plus optional `hours`, `minutes`) counts from enrolment: Day 0, 2, 4 is
  0, 2, 4, never the gap. Each step must be later than the one before.
- A body file is plain text (a blank line starts a paragraph) or HTML.
- `"keep": true` is a step that is not an email (a call task, a text): only its
  timing and place are managed. Step names are how live steps are matched, so keep them stable.
- `email_type`: `marketing` (default: unsubscribe footer, honours opt-outs),
  `branded`, or `gmail`. A new sequence can carry `"settings": {"respect_business_hours": true}`.

## Step 2: plan, lint, sync

```bash
python ~/.claude/bos-run.py wire-nurture-sequence plan sequence.json
python ~/.claude/bos-run.py tool lint-sequence --drafts <the lint-drafts.json path plan prints>
python ~/.claude/bos-run.py wire-nurture-sequence sync sequence.json --confirm
```

`plan` lists every step as SAME, CREATE or UPDATE (with what changes) and any EXTRA
live step that is not in the file. Show it to the person and get a yes before
`sync --confirm`. Fix lint fails first (`lint-nurture-sequence` explains them).
Sync creates a missing sequence switched OFF, renumbers safely, then re-reads the
workspace and says whether it now matches. Extra live steps are left alone; only
`sync --confirm --prune` removes them, and only after the person agrees.

## Step 3: test every email

```bash
python ~/.claude/bos-run.py wire-nurture-sequence test sequence.json --test-to <their address> --confirm
```

Sends one test copy of each email step (the live version; `--from-file` for the
file's, `--step "<name>"` for one) to up to 5 of the person's own addresses. Merge
fields such as `{{contact.first_name}}` show as written in a test.

## Step 4: verify

```bash
python ~/.claude/bos-run.py wire-nurture-sequence verify sequence.json
```

MATCHES, or DIFFERS with the steps that drifted (exit code 1). Run it after any edit
in the app, and before telling the person it is done.

## Rules

- Never write new copy here: that is `design-nurture-sequence`. Change a body by editing its file and syncing.
- A new sequence starts switched off. Switching it on, and choosing who is enrolled,
  is the person's call in the app. Say so.
- Editing a delay does not move people already enrolled; they keep their dates.
- Anything that comes back waiting for approval has not happened: give the link and stop.
- After it is live, `nurture-health` shows how each step performs.

End with the step table (day, name, subject), whether it matches, and whether the sequence is on.
