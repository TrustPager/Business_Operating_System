#!/usr/bin/env python3
"""Where BOS skills and tools live: the default set and the optional extras pack.

The default install carries the skills that run a business on TrustPager
(`skills/`) and the tools they need (`tools/`). Optional extras (video, social
content, ads, general business coaching, and the render studios) live under
`extras/`:

    extras/skills/<name>/SKILL.md     optional skills, same shape as skills/
    extras/tools/<tool>.py            tools only the extras use
    extras/studio/<studio>/           the render studios

Every tool that walks skills or resolves one by name goes through this module,
so the layout is decided in one place. Import-safe name (no hyphen), standard
library only.
"""

from __future__ import annotations

from pathlib import Path
from typing import Iterator

BOS_HOME = Path(__file__).resolve().parent.parent

DEFAULT_PACK = "default"
EXTRAS_PACK = "extras"


def _is_bare_name(name: str) -> bool:
    """True for a plain folder or file name (no separators, not `.` or `..`)."""
    return (bool(name) and name != "." and "/" not in name and "\\" not in name
            and ".." not in name)


def skills_dir(root: Path | None = None) -> Path:
    """The default skills folder: <root>/skills."""
    return (root or BOS_HOME) / "skills"


def extras_dir(root: Path | None = None) -> Path:
    """The extras pack folder: <root>/extras."""
    return (root or BOS_HOME) / "extras"


def extras_skills_dir(root: Path | None = None) -> Path:
    """The optional skills folder: <root>/extras/skills."""
    return extras_dir(root) / "skills"


def extras_tools_dir(root: Path | None = None) -> Path:
    """Tools only the extras use: <root>/extras/tools."""
    return extras_dir(root) / "tools"


def extras_studio_dir(root: Path | None = None) -> Path:
    """The render studios: <root>/extras/studio."""
    return extras_dir(root) / "studio"


def skill_roots(root: Path | None = None,
                include_extras: bool = True) -> list[tuple[str, Path]]:
    """The skill folders to search, in priority order, as (pack, dir)."""
    roots = [(DEFAULT_PACK, skills_dir(root))]
    if include_extras:
        roots.append((EXTRAS_PACK, extras_skills_dir(root)))
    return roots


def iter_skills(root: Path | None = None,
                include_extras: bool = True) -> Iterator[tuple[str, Path, str]]:
    """Yield (name, skill_dir, pack) for every folder holding a SKILL.md.

    Default skills first, then extras, each sorted by name. A name present in
    both places is yielded once, from the default set (the default copy wins,
    the same order `find_skill_dir` uses).
    """
    seen: set[str] = set()
    for pack, base in skill_roots(root, include_extras):
        if not base.is_dir():
            continue
        for skill_md in sorted(base.glob("*/SKILL.md")):
            name = skill_md.parent.name
            if name in seen:
                continue
            seen.add(name)
            yield name, skill_md.parent, pack


def find_skill_dir(name: str, root: Path | None = None,
                   include_extras: bool = True) -> Path | None:
    """The folder of skill `name` (default set first, then extras), or None.

    `name` must be a bare folder name: anything with a path separator or a
    `..` part is refused (None), so a name can never reach outside the packs.
    """
    if not _is_bare_name(name):
        return None
    for _pack, base in skill_roots(root, include_extras):
        candidate = base / name
        if candidate.is_dir():
            return candidate
    return None


def pack_of(name: str, root: Path | None = None) -> str | None:
    """`default` or `extras` for skill `name`, or None when it does not exist."""
    if not _is_bare_name(name):
        return None
    for pack, base in skill_roots(root, include_extras=True):
        if (base / name).is_dir():
            return pack
    return None


def extras_skill_names(root: Path | None = None) -> list[str]:
    """Names of every skill in the extras pack, sorted."""
    base = extras_skills_dir(root)
    if not base.is_dir():
        return []
    return sorted(p.parent.name for p in base.glob("*/SKILL.md"))


def find_tool(filename: str, root: Path | None = None) -> Path | None:
    """A tool script by file name: tools/ first, then extras/tools/, or None."""
    if not _is_bare_name(filename):
        return None
    for base in ((root or BOS_HOME) / "tools", extras_tools_dir(root)):
        candidate = base / filename
        if candidate.is_file():
            return candidate
    return None
