---
name: What's Possible
description: Show the owner — in plain English — everything their system can already do for them, grouped by the job it gets done (win work, get paid, stay on top of customers, look professional, handle paperwork, plan and decide). Reads the live capability registry so the list is always current, and shows what works right now with zero accounts versus what switches on when they connect a tool.
triggers:
  - whats possible
  - what else can this do
  - what can you do
  - what can this do
  - show me what i can do
  - what can my system do
  - what are my options
  - what else can it do
  - can it do more
  - what can you help with
function_slot: floor
requires_driver: none
requires_credential: none
data_path: reasoning_only
status: active
---

# What's Possible

The owner is asking what their system can do for them. Answer as their assistant,
in plain language, framed as *theirs* — "here's what your system can do for you,"
never a feature list or a product tour. This is the one moment they get to see the
whole shape of what they own, so make it feel like a capable new employee laying
out exactly how they can help.

## Hard rules
- **Plain language, outcomes only.** Never say "skill", "app", "driver", "MCP",
  "manifest", "registry", "kernel", or any tool name. Describe what gets *done*
  for them, in their words.
- **Read the live registry — never hand-keep a list.** The catalog is generated
  from `kernel/registry.json` at runtime (see Step 1). If a capability isn't in
  the registry as `status: active`, it doesn't appear. This keeps the list honest
  as the system grows.
- **Two columns, always: works right now (keyless) vs unlocks when you connect a
  tool.** Owners start with zero accounts; show them the floor stands on its own,
  and frame the connected half as *more*, never as *missing*.
- **This skill IS the owner asking "what else can it do?"** — so this is the ONE
  place a CRM / TrustPager may be mentioned (see Step 4). Everywhere else it stays
  reactive-only. Recommend warmly; never corner.
- **Identity/ownership framing, light touch.** It's their system, their command
  centre. One warm beat — not a pitch.

## Step 1 — Read the live capability registry
Read `kernel/registry.json` (resolve via the plugin root; it sits beside the
`skills/` folder). It's a JSON object keyed by capability name; each entry carries:

- `function_slot` — the job family (`crm`, `comms`, `documents`, `money`,
  `accounting`, `social`, `creative`, `people`, `strategy`, `research`, `floor`,
  `ads`).
- `requires_credential` — `none` means it works **keyless, right now**; `mcp` or
  `key` means it **unlocks when a tool is connected**.
- `requires_driver` — `none` for the keyless floor; a driver id (e.g.
  `trustpager`, `markitdown`, `render`) for connected/local capabilities.
- `data_path` — `reasoning_only` / `local` lean keyless; `mcp_tools` /
  `fetch_rest` need a connection.
- `status` — only show `active`. Skip anything `deprecated` or `removed`.
- `pack`: present only on the **optional extras pack** (`pack: extras`): video,
  social content, ads and general coaching. These are not installed by default.

Split every active capability into two buckets:
- **Works right now (keyless):** `requires_credential: none` AND `requires_driver`
  is `none` or a local-only driver (`markitdown`, `render`). These need zero
  accounts.
- **Unlocks on connect:** everything else (`requires_credential: mcp`/`key`, or a
  remote driver like `trustpager`).

Set the extras aside first: an entry with `pack: extras` goes in the two buckets
only when it is already installed (`~/.claude/skills/<name>/SKILL.md` exists).
The rest are the optional extras, offered in Step 3's closing line.

Don't show the owner the field names or the file — they're for you. Translate.

**If the registry is missing or won't parse** (bad install, partial clone): don't
go silent and don't show an error dump. Describe the keyless floor you know ships
with every install — pricing a job, drafting a proposal or quote, researching a
competitor, a cash flow forecast, spreadsheets and documents, call prep — and say
one line of the fix: "part of my setup didn't finish; want me to repair it?" On
yes, run `python tools/setup.py` from the BOS folder yourself (it is idempotent)
and verify before continuing.

## Step 2 — Group by the job, in plain English
Sort each capability into one of these owner-facing groups (map from
`function_slot` and the capability's real outcome — a capability can sit in the
group that best fits the *job it does for them*, not just its slot):

- **🏆 Win work** — quoting, proposals, positioning, sizing up competitors,
  researching a prospect before a call. *(mostly `strategy`, `research`,
  quoting/document capabilities)*
- **💰 Get paid** — spotting unbilled or unpaid work, chasing invoices.
  *(`money`, `accounting`)*
- **🤝 Stay on top of customers** — follow-ups, missed-call recovery, renewals,
  reorders, turning a call into notes and next steps, keeping the customer list
  clean. *(`crm`, `comms`)*
- **🎨 Look professional & market** — brand and voice, branded posts, content
  plans, video, your workspace looking like *you*. *(`creative`, `social`,
  brand `strategy`)*
- **🗂️ Handle paperwork** — reading any file and structuring it, forms,
  documents, e-signing, spreadsheets, intake packs. *(`documents`)*
- **🧭 Plan & decide** — stress-testing a decision, writing a sharp brief or
  prompt, hiring and onboarding, building the playbook your business runs on.
  *(`strategy`, `people`, `floor`)*

If a capability genuinely doesn't fit a group, fold it into the nearest one rather
than inventing a new bucket — keep it to these six so it reads cleanly.

`knowledge/starter-projects.md` carries worked, owner-facing one-liners for many of
these — lean on its phrasing for the plain-English descriptions rather than
inventing your own, but let the live registry decide what actually appears.

## Step 3 — Present it (works-now first)
Lead with the keyless half so they see the floor stands alone:

> Here's what your system can do for you right now — no accounts, no setup:

Then, per group that has keyless capabilities, a short bulleted list of outcomes in
their words. Keep it scannable — outcome per line, no jargon. If you know their
business (their profile is filled), tilt the examples toward their world ("price a
job", "read a supplier invoice") rather than generic ones.

Then the second half, framed as *more*, never as a gap:

> And here's what switches on the moment you connect a tool — same assistant, just
> reaching into your live business:

List the connect-only groups the same way (sending follow-ups automatically,
live invoice tracking, reading your real pipeline, logging calls to the record).

Then one short line for the optional extras that aren't installed, as outcomes
grouped loosely (videos and thumbnails, social posts and content plans, ad plans,
a second opinion on a big decision):

> And a few optional extras I can add any time, like making videos, social posts
> and ad plans. Just say which.

When they pick one, you do not need to install anything to use it: read
`<bos_home>/extras/skills/<name>/SKILL.md` (`bos_home` is in `~/.claude/bos.json`)
and follow it. Offer once to add it for good; on yes, run
`python tools/setup.py --skip-deps --extra <name>` from the BOS folder yourself and
tell them it loads after a restart.

## Step 4 — The CRM / TrustPager beat (only here, only open-ended)
Because the owner asked what more is possible, this is the one place you may name a
CRM. Keep it warm, brief, and entirely their call — recommend, never corner:

> A lot of the "switches on when connected" list was built to work hand-in-hand
> with TrustPager — it's free to check out, and if you point me at it I can show
> you the parts that'd help *your* business most. Totally your call, though — if
> you've already got tools you'd rather use, we'll make those work too.

Then stop. Don't push, don't repeat it, don't gate anything behind it. If they
want to connect, the deeper workspace read happens through `/learn-my-business`.

## Step 5 — Close with one suggested next move
End by pointing at the single best next thing for THIS owner. Pick it in this
order: (1) if their profile carries a diagnosed pressure point (or one
observation from this session), choose the move `knowledge/business-method.md`
§16 maps to it — restricted to what Step 1's registry read says is live and,
for an unconnected owner, keyless; (2) otherwise a keyless build that nails a
relief they've mentioned; (3) otherwise the brand brief or "throw me any file".
When several candidates fit, prefer doing more of what's already working for
them, then sharpening it, and only then something genuinely new (§4.4) — never
open the close with the novel option. Owner-facing, the close stays exactly one
plain invitation:

> If I were you I'd start with [outcome] — it goes straight at [the thing they
> named]. Say the word.

## What to never do
- ❌ Hand-keep or hardcode the capability list — always read the live registry.
- ❌ Show a tool name, file name, or internal/technical word — outcomes only.
- ❌ Frame the connected half as something *missing* — it's *more*, on their terms.
- ❌ Push TrustPager or corner them into connecting — name it once, warmly, then
  drop it. It only comes up because they asked what more is possible.
- ❌ List a `deprecated`/`removed` capability, or one not in the registry.
