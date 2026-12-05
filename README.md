# Business Operating System

**Run your business from Claude.**

A library of skills, Python scripts, slash commands, and templates that turn Claude Code into a hands-on operator for your business on TrustPager: writing your proposals, pricing your work, researching a competitor, turning a photo into a quote, prepping you for the next call. It works on day one with no accounts and no setup, and grows deeper when you connect the tools you already use.

---

## Start here

**New? Type `/start-here`.** Your assistant introduces itself, reflects back what it already understands about your business from a 60-second brain-dump (no accounts, no files, nothing to install), then thinks alongside you toward your goal, like a sharp operator who started today. For an owner who wants to dig in, that back-and-forth is the win; if you're pressed for time it moves straight to a tangible result. Once it has earned the understanding, it recommends the first thing to build with you.

```
You:    /start-here
Claude: Right, I'm your new AI assistant. Tell me what you do, who it's for,
        and what eats most of your week. Got a website? Drop it in and I'll do
        my own homework.
You:    "Solo sparky in Geelong, flat out, but I want to grow."
Claude: → here's your business as I now understand it
        → you're booked solid and closing nearly every quote, so the fastest
          way to grow isn't more leads, it's your pricing. Here's why, and
          the first thing I'd build with you.
```

That's the keyless floor: a sharp operator thinking alongside you from minute one, then real work when you're ready. From there `/whats-possible` shows everything your system can already do.

---

## What this is

Business Operating System (BOS) is a free, open-source pack you install once into Claude Code. After that, talking to Claude is the same as running your business, because every skill in here is a battle-tested workflow distilled from real operations.

You don't need to learn an API. You don't need to memorise tool names. You ask Claude to do the thing. Claude calls the right tools, in the right order, with the right safeguards.

**The keyless floor works on day one.** No accounts. No subscription. No API key. Real wins from minute one. (Keyless means no accounts and no keys. A few wins that read the live web, like researching a competitor, use your internet connection at the moment you ask; everything else runs fully on your machine.)

**TrustPager is the optional deepener.** Connect it when you want always-on workflows: live pipeline, automations, server-side reports, nurture sequences running in the background. It needs a subscription and a connection step. When you're ready, those workflows switch on automatically.

---

## What's in the box

The complete, up-to-date capability list lives in [docs/CAPABILITIES.md](./docs/CAPABILITIES.md). That doc is generated directly from the plugin and is the single source of truth; this section gives you the shape.

The default install is deliberately lean: the skills that run a business on TrustPager, plus the money and paperwork jobs a trade or service business does every week. Video, social media content, ads and general business coaching moved into an [optional extras pack](#the-optional-extras-pack) that stays on your computer and installs only when you ask.

### Keyless day-one wins

Everything below works the moment you install BOS. No account, no key, no setup beyond the install itself.

**Win work**
- Price a job with your margin shown
- Turn a site photo into a drafted quote or proposal
- Write the proposal that closes the deal, in your voice
- Research a competitor's positioning and pricing
- See how findable you are online and what to fix first

**Know your numbers**
- Profit per job (every cost counted, margin shown as a dollar figure)
- Cash flow forecast (week-by-week, live spreadsheet, change a number and the balance updates)
- BAS estimate for Australian businesses (G1, 1A, 1B shown and cited)
- Renewal tracker (licences, insurances, certifications, days-until-renewal auto-calculated)

**Your brand and voice**
- Brand strategy from how you already talk about your work
- Your company voice and personal voice, so every draft sounds like you

**Paperwork and documents**
- Extract data from any file: PDF, Word, Excel, scanned image, HTML
- Turn a paper form or contract into a reusable digital template
- Spreadsheets you can open and use today (job tracker, cashflow, lead log)
- A firm, professional letter (variation, dispute, payment terms) in your voice
- A clean write-up of a recorded call or meeting

**Your team and your setup**
- Onboard a new team member with your standards baked in
- Answer any "how do I do this in TrustPager" question from the real documentation on your computer

### The optional extras pack

Not installed by default, so the everyday set stays light. Everything in it still works, keyless where it always was:

- **Video and YouTube:** script, scene plan, voiceover, render and package a video; channel research and plans; thumbnails (the render studios live in `extras/studio/`)
- **Social media content:** social strategy, content calendar, post copy, branded post graphics, product descriptions
- **Ads:** an ad plan, and Meta Ads campaigns once connected
- **General coaching and writing:** pressure-test a decision, the operator's read of your next move, a roadmap, referrals, proof stories, call coaching, a pre-meeting research brief, job ads, policies, prompts, document comparison

Ask your assistant for any of them and it uses the extra straight from your computer, then offers to add it for good. To install the whole pack at once: `python tools/setup.py --with-extras` (or `bos init --with-extras`). Updating never removes a skill you already have, so anything you used before it moved into the pack keeps working and keeps updating. The full list is at the end of [docs/CAPABILITIES.md](./docs/CAPABILITIES.md).

### Switches on when you connect TrustPager

TrustPager is a CRM platform built for small service businesses. Connecting it (subscription required, a connection step documented in [INSTALL.md](./INSTALL.md)) unlocks the always-on workflows:

- Morning briefing across your live pipeline, tasks, and messages
- Follow-up radar: deals gone quiet, draft re-engagement ready to approve
- Missed call recovery: draft the text or callback message, ready to send
- Live lead triage with first-response drafts
- Call logging: recap captured, deal updated, next step scheduled
- Email drafts and sends in your tone
- Automations: describe a repetitive task, get a working trigger-action built
- Automation health-check: which are firing, stale, erroring, and why
- Nurture sequences: draft, wire live, check health per step
- Recurring reports emailed to you on a schedule
- Documents, forms, and e-signing with open/sign/submit tracking
- Team tools: delegate work, review drafts before they reach a customer, weekly rollup

See [docs/CAPABILITIES.md](./docs/CAPABILITIES.md) for the full breakdown, split by tier.

---

## Who this is for

You run a 2-10 person business and you want things to stop slipping through the cracks. Trades, ecommerce, hospitality, allied health, consulting, small manufacturing, any shape of small business. You want an AI that actually does the work, not just tells you about it. And you want it to work today, not after nine months of setup.

BOS is built for that.

---

## How to install

The easiest path: tell Claude to get the Business Operating System for you.

```
You:    Go get the Business Operating System from TrustPager on GitHub.
Claude: → clones the public repo
        → installs the small helper libraries (document reading, PDF tools)
        → no key required, no account needed
```

Then fully close and reopen Claude Code (skills load at startup) and type `/start-here`.

Full step-by-step, including how to connect TrustPager when you're ready: **[INSTALL.md](./INSTALL.md)**

If anything is ever missing, your assistant offers to add it and does it for you, so you never need to run a command yourself. See [knowledge/setup-and-dependencies.md](./knowledge/setup-and-dependencies.md).

---

## Going deeper: connect your business

`/start-here` gets you operating keyless. When you're ready for the always-on workflows, connect TrustPager (see [INSTALL.md](./INSTALL.md)), then run `/learn-my-business`.

**`/learn-my-business`** reads your live workspace and writes your `CLAUDE.md` for you: your real pipeline, products, and brand, with the gotchas for your line of work. Re-run it whenever your workspace changes. (`/start-here` already wrote a first profile from your brain-dump; this enriches it from live data once you're connected.)

Prefer to do it by hand? Start from the [generic template](./templates/CLAUDE.md) and fill in the blanks. Business gotchas live in [knowledge/industry-notes.md](./knowledge/industry-notes.md), organised by business shape (service/professional, trades, product-seller, hospitality, clinic/appointment, courses/community/coaching, software/digital-product; that file owns the full list) with the per-vertical specifics nested inside.

---

## TrustPager: the optional deepener

TrustPager is a CRM, automation, and client portal platform built for Australian service businesses. BOS was built alongside it, and the two work hand-in-hand.

What connecting TrustPager adds:

- A live pipeline your assistant reads and updates
- Automations that run server-side with no browser open
- Nurture sequences that enrol, send, and report on their own
- Documents, forms, and e-signing with tracked envelopes
- Recurring email reports to you and your team
- Voice agents that answer your calls when you can't

You don't need TrustPager to get real value from BOS. When you're ready for the always-on layer, it's there. Sign up at [trustpager.com](https://trustpager.com) and follow the connection steps in [INSTALL.md](./INSTALL.md).

---

## What's a skill?

A skill is a small Markdown file Claude reads automatically when you mention what you want to do. There's no UI, no menu, no click-through wizard. You say "what should I charge for this job" and `/price-my-work` fires.

Every skill in here:
- Is open source and inspectable: read the source, modify it, fork it
- Only ever talks to your own workspace (never anyone else's)
- Asks before doing anything destructive
- Logs what it did, so you can see the trail: every write a skill's own script makes lands in `~/.claude/bos-journal/` (read it any time with `python tools/journal.py`), and writes made through the TrustPager connection are logged server-side in your workspace's own action history

The live list of every active capability lives in [`kernel/registry.json`](./kernel/registry.json), generated from the skills by `tools/registry-generator.py`. It lists the default set (`skills/`) and the optional extras pack (`extras/skills/`, each entry marked `"pack": "extras"`), so it stays the one record of everything that exists. From that same registry, `tools/export-capabilities.py` generates [`docs/CAPABILITIES.md`](./docs/CAPABILITIES.md): the plain-language, GTM-facing capability list, grouped by the job each capability gets done and split into what works keyless versus what switches on when you connect a tool. That doc is the single source of truth for what BOS can do. External docs and go-to-market material should reference it rather than restating the feature list, so the story never drifts from the plugin. Both are CI-checked for freshness, so neither can go stale.

## Subagents

Some work is heavy enough that it should run in its own context rather than flooding your conversation. BOS ships two subagents Claude delegates to automatically when the task fits. They live in [agents/](./agents/):

- **`workspace-analyst`**: read-only deep dives. Full pipeline sweeps, automation/nurture health audits, data-quality scans. It does the fanning-out and hands back the conclusion, not the raw data. Never writes.
- **`nurture-architect`**: the marketing pack's long reads: building the customer-voice synthesis from every transcript, authoring the brand docs, drafting a sequence. It produces drafts for you to review; deploying them stays in the main thread after your approval.

---

## Want to add a skill?

Pull requests welcome. The [skills/](./skills/) directory has the format. A skill belongs in the default set when it reads or writes a TrustPager workspace, keeps the kit usable, or handles the weekly money and paperwork; anything else goes in [extras/skills/](./extras/skills/). Start with [skills/sweep-my-day/SKILL.md](./skills/sweep-my-day/SKILL.md) as the gold-standard example.

---

## What this is not

- **Not a TrustPager requirement.** BOS works fully keyless from day one. TrustPager is the optional layer that adds always-on workflows; it is not a prerequisite.
- **Not a chat widget.** Claude Code runs on your machine. Your data stays in your workspace.
- **Not for everyone.** If you have already automated your way out of all of this in Salesforce, you probably don't need it.

---

## Something not working?

The [troubleshooting section in INSTALL.md](./INSTALL.md#troubleshooting) covers the common cases: skills not appearing, a missing library, the launcher, and the TrustPager connection check. Or describe the problem to your assistant and run `/report-an-issue`.

---

## Licence

MIT. Use it, fork it, ship it. See [LICENSE](./LICENSE).

---

## Australian made

Built in Byron and Melbourne, where every customer call ends with "no worries."

[trustpager.com](https://trustpager.com) · [docs](https://docs.trustpager.com)
