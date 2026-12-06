"""Shared rules for a client portal's design: which settings are design, and what a portal changed.

Used by set-up-a-portal (copy a portal's design onto its template, reset a portal to its design)
and check-my-portals (show each portal's own changes from its design).

How the platform works (GET /portals/:id, config): a portal made from a template follows it. The
template's DESIGN keys (DESIGN_KEYS below) are re-applied to every portal made from it, and each
portal keeps only its own recorded changes in config.overrides, which the database computes on
every write (never write it). In overrides a key holds the portal's own value, {"$removed": true}
means the design has it and this portal does not, and `menus` is
{remove: [tab id], edit: {tab id: tab}, add: [tab], order: [tab id]} or {replace: [tabs]}.

Standard library only. No API calls.
"""

from __future__ import annotations

import copy
import re
from typing import Any

# The settings a template's design carries to every portal made from it.
DESIGN_KEYS = ("menus", "home", "branding", "welcome", "contact", "nav", "description")
KEY_LABELS = {"menus": "tabs", "home": "home page", "branding": "branding", "welcome": "welcome message",
              "contact": "contact card", "nav": "navigation", "description": "invite email blurb"}
REMOVED = {"$removed": True}
# Sidebar entries that point at one record belonging to a single job, not the whole workspace.
JOB_SPECIFIC_ENTRIES = ("booking",)


def _short(value: Any, n: int = 60) -> str:
    text = re.sub(r"<[^>]+>", " ", str(value if value is not None else ""))
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= n else text[:n] + "..."


def tab_names(menus: Any) -> dict[str, str]:
    """Tab id -> label, for describing changes in words."""
    return {str(m.get("id")): str(m.get("label") or m.get("id")) for m in menus or [] if isinstance(m, dict)}


def describe_overrides(overrides: Any, design: dict[str, Any] | None = None,
                       current: dict[str, Any] | None = None) -> list[str]:
    """A portal's own changes from its design, one plain sentence each. [] when it matches its design.

    With `design` (the template's config) and `current` (the portal's config), a recorded change
    whose key now matches the design is left out: the platform recomputes overrides only when the
    portal itself is written, so after a template edit they can still list a change the design
    has since taken on.
    """
    if not isinstance(overrides, dict):
        return []
    names = tab_names((design or {}).get("menus"))
    out: list[str] = []
    for key, val in overrides.items():
        if design is not None and current is not None and key in DESIGN_KEYS \
                and (key in design) == (key in current) and design.get(key) == current.get(key):
            continue
        label = KEY_LABELS.get(key, key)
        if val == REMOVED:
            out.append(f"removes the design's {label}")
            continue
        if key == "menus" and isinstance(val, dict):
            if isinstance(val.get("replace"), list):
                out.append("uses its own tabs instead of the design's: "
                           + ", ".join(str(t.get("label") or t.get("id")) for t in val["replace"] if isinstance(t, dict)))
                continue
            if val.get("add"):
                out.append("adds tab(s): " + ", ".join(str(t.get("label") or t.get("id"))
                                                     for t in val["add"] if isinstance(t, dict)))
            if val.get("remove"):
                out.append("removes the design's tab(s): " + ", ".join(names.get(str(t), str(t)) for t in val["remove"]))
            if isinstance(val.get("edit"), dict) and val["edit"]:
                parts = []
                for tid, tab in val["edit"].items():
                    tab = tab if isinstance(tab, dict) else {}
                    shows = ", ".join(str(e.get("label") or e.get("type")) for e in tab.get("sidebar") or []
                                      if isinstance(e, dict)) or "no sections"
                    parts.append(f"{tab.get('label') or names.get(str(tid), tid)} (shows {shows})")
                out.append("changes tab(s): " + "; ".join(parts))
            if val.get("order"):
                out.append("puts the tabs in its own order")
            continue
        if isinstance(val, dict):
            bits = [f"{k} \"{_short(v)}\"" for k, v in val.items() if not isinstance(v, (dict, list))]
            bits += [f"{k} (changed)" for k, v in val.items() if isinstance(v, (dict, list))]
            out.append(f"its own {label}: " + (", ".join(bits) or "(changed)"))
        else:
            out.append(f"its own {label}: \"{_short(val)}\"")
    return out


def design_of(config: dict[str, Any] | None) -> dict[str, Any]:
    """Only the design keys of a portal or template config (a deep copy)."""
    cfg = config or {}
    return {k: copy.deepcopy(cfg[k]) for k in DESIGN_KEYS if k in cfg}


def with_design(target: dict[str, Any] | None, design: dict[str, Any]) -> dict[str, Any]:
    """`target` config with its design keys replaced by `design` (a key `design` lacks is removed).

    Everything else on the target is kept: anchor, templateId, referral, stakeholder, data
    sharing, template content, default members. `overrides` is dropped: the platform recomputes it.
    """
    out = copy.deepcopy(target or {})
    out.pop("overrides", None)
    for k in DESIGN_KEYS:
        if k in design:
            out[k] = copy.deepcopy(design[k])
        else:
            out.pop(k, None)
    return out


def design_changes(before: dict[str, Any] | None, after: dict[str, Any] | None) -> list[str]:
    """What changes, key by key, when the design `before` becomes `after`. [] when they match."""
    b, a = before or {}, after or {}
    out = []
    for k in DESIGN_KEYS:
        if b.get(k) == a.get(k):
            continue
        label = KEY_LABELS.get(k, k)
        if k not in a:
            out.append(f"the {label} is removed")
        elif k not in b:
            out.append(f"the {label} is added")
        elif k == "menus":
            old, new = tab_names(b.get(k)), tab_names(a.get(k))
            added = [new[t] for t in new if t not in old]
            gone = [old[t] for t in old if t not in new]
            kept_changed = [new[t] for t in new if t in old and
                            next((m for m in a[k] if str(m.get("id")) == t), None) !=
                            next((m for m in b[k] if str(m.get("id")) == t), None)]
            bits = ([f"adds {', '.join(added)}"] if added else []) + ([f"removes {', '.join(gone)}"] if gone else []) \
                + ([f"changes {', '.join(kept_changed)}"] if kept_changed else [])
            if not bits and list(old) != list(new):
                bits = ["reorders them"]
            out.append("tabs: " + ("; ".join(bits) or "changed"))
        else:
            out.append(f"the {label} changes")
    return out


def job_specific_entries(design: dict[str, Any]) -> list[str]:
    """Tabs showing one record that belongs to a single job (a specific booking): wrong on a design."""
    found = []
    for m in design.get("menus") or []:
        for e in (m.get("sidebar") or []) if isinstance(m, dict) else []:
            if isinstance(e, dict) and e.get("type") in JOB_SPECIFIC_ENTRIES and e.get("ref"):
                found.append(f"{m.get('label')}: {e.get('label') or e.get('type')}")
    return found
