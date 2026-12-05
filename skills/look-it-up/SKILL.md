---
name: Look It Up
description: Answer any "how do I do this in TrustPager" or "can TrustPager do this" question from the real documentation, which lives on this computer as plain files and keeps itself current. Covers every help center article and every API endpoint. Use this before guessing, and before telling anyone something cannot be done.
triggers:
  - how do i
  - how do you
  - can trustpager
  - does trustpager
  - where do i find
  - is there a way to
  - look it up
  - check the docs
  - check the help center
  - what does this setting do
function_slot: floor
requires_driver: none
requires_credential: none
data_path: local
status: active
---

# /look-it-up

The full TrustPager documentation is on this computer as plain files, so the
right answer is one search away. Search first, then answer. Never answer a
"how do I" or "can it" question from memory.

## Step 1: make sure the files are current

```
python ~/.claude/bos-run.py tool update-docs
```

It downloads only what changed and needs no API key. If it says the docs are up
to date, carry on. If there is no internet, use the files already there and say
they may be a little old.

## Step 2: search

The files are in `~/.claude/bos-docs/`.

| The question is about | Search here |
|---|---|
| Using the app: screens, settings, steps | `help-center/articles/` (one file per article) |
| What the API can do, fields, permissions | `api-docs/api/` (one file per resource and per endpoint) |
| Worked API recipes | `api-docs/cookbook/` |

Use your file search tool on those folders, with the words the person used and
one or two other words they might have meant. The shell works too:

```
grep -ril "recurring invoice" ~/.claude/bos-docs/help-center/articles | head
grep -rl "MCP tool:.*create_contact" ~/.claude/bos-docs/api-docs/api
```

Each folder has a `README.md` listing everything in it. Read the two or three
best files in full before answering.

## Step 3: answer

1. Give the steps in plain words, in order, using the names the article uses
   for buttons and pages.
2. Give the article's web address so the person can read it themselves. It is
   on the line that starts `Web address:` near the top of every article file.
   Never give the file path as the place to read it.
3. If the task can be done for them through the API, offer to do it, and use
   the `write-a-script` skill when it is more than one call.

## When nothing matches

1. Search again with different words before deciding it is not there.
2. Run `python ~/.claude/bos-run.py tool find-capability "<the goal>"` to search the API by goal.
3. Only then say you could not find it, say what you searched for, and offer to
   send the question to TrustPager with the `report-an-issue` skill.
