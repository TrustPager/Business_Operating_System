"""Drift guard: the committed docs/CAPABILITIES.md must be FRESH vs the registry.

docs/CAPABILITIES.md is the GTM-facing capability doc, GENERATED from
kernel/registry.json (plus each skill's SKILL.md name/description) by
tools/export-capabilities.py. The risk is silent drift: someone adds, removes,
or re-tiers a skill — so the registry changes — but forgets to re-export, and
the GTM doc the AI-BOS project cites no longer reflects what the plugin does.
This test is the unit-level guard against that: it rebuilds the doc in memory
from the committed registry + skills and asserts it is byte-for-byte identical
to the committed docs/CAPABILITIES.md.

If this test fails, the fix is NOT to edit this test — it is to run
``python tools/export-capabilities.py`` and commit the regenerated doc.

Offline-safe: no network, no key. Run:
    python -m unittest tests.test_capabilities_fresh
    python -m unittest discover -s tests
"""

import importlib.util
import json
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
# kebab-case filename can't be `import`ed directly — load by path, the same
# trick test_registry_fresh.py uses for the registry generator.
_GEN_PATH = REPO / "tools" / "export-capabilities.py"
_spec = importlib.util.spec_from_file_location("export_capabilities", _GEN_PATH)
gen = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gen)  # type: ignore[union-attr]

_SKILLS_DIR = REPO / "skills"
_EXTRAS_DIR = REPO / "extras" / "skills"
_REGISTRY_PATH = REPO / "kernel" / "registry.json"
_CAPABILITIES_PATH = REPO / "docs" / "CAPABILITIES.md"

# Heavy render-studio apps (D13): must appear under the heavier-setup subgroup,
# not the cold-day-one "Works now (keyless)" block.
_HEAVY_RENDER_APPS = gen._HEAVY_RENDER_APPS

# The subgroup labels as they appear in the generated doc.
_COLD_WIN_LABEL = "**Works now (keyless)**"
_HEAVY_LABEL = "**Keyless, heavier setup (optional studios)**"


class TestCapabilitiesFresh(unittest.TestCase):
    def test_committed_capabilities_matches_fresh_export(self):
        """The committed CAPABILITIES.md equals a fresh build from the registry.

        Built the SAME way the writer builds it (build_capabilities over the
        committed registry + skills), compared byte-for-byte against the
        committed file's exact text.
        """
        registry = json.loads(_REGISTRY_PATH.read_text(encoding="utf-8"))
        fresh = gen.build_capabilities(registry, _SKILLS_DIR)
        committed = _CAPABILITIES_PATH.read_text(encoding="utf-8")
        self.assertEqual(
            fresh,
            committed,
            "docs/CAPABILITIES.md is STALE — it drifted from "
            "kernel/registry.json. Regenerate it: "
            "`python tools/export-capabilities.py` and commit the result. "
            "(Do not edit this test to make it pass.)",
        )

    def _apps(self, registry, pack_extras: bool) -> dict[str, str]:
        """plain-name (lower) -> app_id for active heavy apps in one pack."""
        out: dict[str, str] = {}
        for app_id in _HEAVY_RENDER_APPS:
            entry = registry.get(app_id, {})
            if entry.get("status") != "active":
                continue
            if (entry.get("pack") == "extras") != pack_extras:
                continue
            base = _EXTRAS_DIR if pack_extras else _SKILLS_DIR
            meta = gen._read_meta(base / app_id / "SKILL.md", app_id)
            out[gen._plain_name(app_id, meta).lower()] = app_id
        return out

    def test_heavy_render_apps_not_in_cold_keyless_block(self):
        """Heavy render-studio apps must not appear in the cold "Works now (keyless)" block.

        D13: make-social-post and make-thumbnail (and any future entry in
        _HEAVY_RENDER_APPS) require the bundled browser/puppeteer render stack.
        They are keyless but NOT instant day-one wins, so they must never land
        in the cold-win block that a README reader would interpret as
        zero-setup. (Today both live in the optional extras pack.)
        """
        committed = _CAPABILITIES_PATH.read_text(encoding="utf-8")
        registry = json.loads(_REGISTRY_PATH.read_text(encoding="utf-8"))
        heavy = {**self._apps(registry, False), **self._apps(registry, True)}
        placed = _bullet_blocks(committed)
        for plain_lower, app_id in heavy.items():
            self.assertNotEqual(
                placed.get(plain_lower), _COLD_WIN_LABEL,
                f"{app_id} appeared under {_COLD_WIN_LABEL!r}: heavy render-studio "
                f"apps must be under {_HEAVY_LABEL!r} or in the extras pack (D13).",
            )

    def test_heavy_render_apps_appear_in_heavier_setup_block(self):
        """Heavy render-studio apps in the DEFAULT set sit in the heavier-setup subgroup.

        The doc must contain the "Keyless, heavier setup (optional studios)"
        label whenever a default-set heavy app is active, and every such app
        must have a bullet under it. Heavy apps in the extras pack are covered
        by test_extras_pack_apps_are_listed_only_in_the_extras_section.
        """
        committed = _CAPABILITIES_PATH.read_text(encoding="utf-8")
        registry = json.loads(_REGISTRY_PATH.read_text(encoding="utf-8"))
        active_heavy = self._apps(registry, False)
        if not active_heavy:
            self.skipTest("No active heavy render apps in the default set.")

        self.assertIn(
            _HEAVY_LABEL,
            committed,
            f"The subgroup label {_HEAVY_LABEL!r} is missing from "
            "docs/CAPABILITIES.md. Regenerate it after updating "
            "export-capabilities.py.",
        )
        placed = _bullet_blocks(committed)
        for plain_lower, app_id in active_heavy.items():
            self.assertEqual(
                placed.get(plain_lower), _HEAVY_LABEL,
                f"{app_id} is in _HEAVY_RENDER_APPS but did not appear under "
                f"{_HEAVY_LABEL!r} in docs/CAPABILITIES.md. Regenerate the doc.",
            )

    def test_extras_pack_apps_are_listed_only_in_the_extras_section(self):
        """Every active extras-pack app sits under the extras heading, and no
        default-set app does, so the doc never presents an extra as installed."""
        committed = _CAPABILITIES_PATH.read_text(encoding="utf-8")
        registry = json.loads(_REGISTRY_PATH.read_text(encoding="utf-8"))
        placed = _bullet_blocks(committed)
        for app_id, entry in registry.items():
            if entry.get("status") != "active":
                continue
            is_extra = entry.get("pack") == "extras"
            base = _EXTRAS_DIR if is_extra else _SKILLS_DIR
            meta = gen._read_meta(base / app_id / "SKILL.md", app_id)
            plain = gen._plain_name(app_id, meta).lower()
            with self.subTest(app=app_id):
                if is_extra:
                    self.assertEqual(placed.get(plain), _EXTRAS_BLOCK,
                                     f"{app_id} is in the extras pack but is not "
                                     "listed under the extras heading")
                else:
                    self.assertNotEqual(placed.get(plain), _EXTRAS_BLOCK,
                                        f"{app_id} is a default skill but is listed "
                                        "under the extras heading")


_EXTRAS_BLOCK = "EXTRAS"


def _bullet_blocks(doc: str) -> dict[str, str]:
    """plain-name (lower) -> the block its bullet sits in.

    The block is the last subgroup label seen inside the current "## " section,
    or _EXTRAS_BLOCK inside the optional extras pack section. A new "## "
    heading resets it, so a bullet can never inherit a label from the section
    above it.
    """
    placed: dict[str, str] = {}
    current = ""
    for line in doc.splitlines():
        stripped = line.strip()
        if stripped.startswith("## "):
            current = _EXTRAS_BLOCK if stripped == gen._EXTRAS_TITLE else ""
            continue
        if stripped in (_COLD_WIN_LABEL, _HEAVY_LABEL,
                        "**Switches on when you connect a tool**"):
            current = stripped
            continue
        if not stripped.startswith("- **"):
            continue
        name_part = stripped[4:]
        close = name_part.find("**")
        if close != -1:
            placed[name_part[:close].lower()] = current
    return placed

if __name__ == "__main__":
    unittest.main()
