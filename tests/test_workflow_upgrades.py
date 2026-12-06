"""The December workflow upgrades: inbox groups and CSV upgrade, shared email body rules, call prep
folders and brief scaffold, quote-into-job intake fields, custom lines and work order details,
portal record sections, home page, promote and reset, and each portal's own changes.

Offline: no network, no key. Run:
    BOS_OFFLINE=1 python -m unittest tests.test_workflow_upgrades
"""

import csv
import json
import os
import subprocess
import sys
import tempfile
import unittest
from importlib import util as importutil
from pathlib import Path
from types import SimpleNamespace

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))

import email_text  # noqa: E402
import portal_design  # noqa: E402
from trustpager_api import BOSError  # noqa: E402


def load(skill):
    spec = importutil.spec_from_file_location(skill.replace("-", "_"), REPO / "skills" / skill / "fetch.py")
    mod = importutil.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class EmailText(unittest.TestCase):
    def test_html_keeps_paragraphs(self):
        text = email_text.html_to_text("<p>One.</p><p>Two<br>three &amp; four</p><script>x()</script>")
        self.assertEqual(text, "One.\n\nTwo\nthree & four")

    def test_text_body_wins(self):
        self.assertEqual(email_text.message_body({"text_body": "Hi\r\n\r\n\r\nthere", "html_body": "<p>x</p>"}),
                         ("Hi\n\nthere", "text"))

    def test_html_wins_when_text_lost_its_paragraphs(self):
        msg = {"text_body": "Hi Jo,\nThanks.\nSam", "html_body": "<p>Hi Jo,</p><p>Thanks.</p><p>Sam</p>"}
        self.assertEqual(email_text.message_body(msg), ("Hi Jo,\n\nThanks.\n\nSam", "html"))
        flat = {"text_body": "Hi Jo,\nThanks.", "html_body": "<div>Hi Jo,</div><div>Thanks.</div>"}
        self.assertEqual(email_text.message_body(flat), ("Hi Jo,\nThanks.", "text"))

    def test_latest_sent_gets_preview_only(self):
        thread = {"last_message_direction": "outbound", "last_message_at": "2026-05-02T07:00:01Z",
                  "last_message_preview": "See you Tuesday."}
        latest = {"direction": "outbound", "created_at": "2026-05-02T07:00:00Z"}
        older = {"direction": "outbound", "created_at": "2026-05-01T07:00:00Z"}
        self.assertEqual(email_text.message_body(latest, thread), ("See you Tuesday.", "preview"))
        self.assertEqual(email_text.message_body(older, thread), (email_text.NO_SENT_BODY, "none"))

    def test_cap(self):
        self.assertTrue(email_text.clean_body("x" * 50, cap=10).endswith("[truncated]"))


class InboxGroups(unittest.TestCase):
    def setUp(self):
        self.mod = load("check-my-inbox")

    def test_first_match_wins_and_other(self):
        groups = self.mod.parse_groups(["Jobs=Jobs,Installs", "Sales=Sales,Leads"])
        self.assertEqual(self.mod.group_for(["sales", "Jobs"], groups), "Jobs")
        self.assertEqual(self.mod.group_for(["Leads"], groups), "Sales")
        self.assertEqual(self.mod.group_for([], groups), "Other")
        self.assertEqual(self.mod.group_for(["Sales"], []), "")

    def test_bad_groups_refused(self):
        for bad in (["Sales"], ["=Sales"], ["Other=Sales"], ["A=x", "a=y"]):
            with self.assertRaises(BOSError):
                self.mod.parse_groups(bad)

    def test_saved_groups_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "inbox-groups.json"
            groups = self.mod.parse_groups(["Sales=Sales,Leads"])
            self.mod.save_groups(path, groups)
            self.assertEqual(self.mod.load_saved_groups(path), groups)

    def _old_csv(self, path):
        with path.open("w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(["message_id", "date_aest", "direction", "category", "from", "to", "client", "subject",
                        "body", "attachments", "unread", "thread_id", "linked_contacts", "pulled_at", "my_note"])
            w.writerow(["in:1", "2026-12-01 09:00", "incoming", "sales", "a", "b", "c", "s", "line one\nline two",
                        "", "", "t1", "", "2026-12-01 10:00", "keep me"])
            w.writerow(["out:2", "2026-12-01 09:05", "sent", "other", "b", "a", "c", "s", "x", "", "", "t1", "",
                        "2026-12-01 10:00", ""])

    def test_old_layout_upgraded_in_place_with_backup(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "inbox.csv"
            self._old_csv(path)
            original = path.read_bytes()
            seen, counts, header, backup = self.mod.read_existing(path, upgrade=True, quiet=True)
            self.assertEqual(seen, {"in:1", "out:2"})
            self.assertEqual(counts, {"t1": 2})
            self.assertTrue(backup and backup.exists())
            self.assertEqual(backup.read_bytes(), original)
            self.assertEqual(header, self.mod.FIELDNAMES + ["my_note"])
            with path.open(encoding="utf-8-sig", newline="") as f:
                rows = list(csv.DictReader(f))
            self.assertEqual([r["message_id"] for r in rows], ["in:1", "out:2"])
            self.assertEqual(rows[0]["date_local"], "2026-12-01 09:00")
            self.assertEqual(rows[0]["group"], "sales")
            self.assertEqual(rows[0]["pipeline"], "")
            self.assertEqual(rows[0]["body"], "line one\nline two")
            self.assertEqual(rows[0]["my_note"], "keep me")
            # A second read is already current: no second backup.
            _s, _c, _h, again = self.mod.read_existing(path, upgrade=True, quiet=True)
            self.assertIsNone(again)

    def test_no_save_leaves_old_file_alone(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "inbox.csv"
            self._old_csv(path)
            original = path.read_bytes()
            seen, _c, _h, backup = self.mod.read_existing(path, upgrade=False, quiet=True)
            self.assertEqual(len(seen), 2)
            self.assertIsNone(backup)
            self.assertEqual(path.read_bytes(), original)
            self.assertEqual(len(list(Path(tmp).iterdir())), 1)

    def test_not_an_inbox_csv_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "other.csv"
            path.write_text("name,email\nx,y\n", encoding="utf-8")
            with self.assertRaises(BOSError):
                self.mod.read_existing(path, upgrade=True, quiet=True)


class CallPrepFolder(unittest.TestCase):
    def setUp(self):
        self.mod = load("prep-for-call")

    def test_out_is_a_parent_folder(self):
        self.assertEqual(self.mod.output_folder("notes", "jo-nguyen"), Path("notes") / "jo-nguyen")

    def test_old_form_kept(self):
        self.assertEqual(self.mod.output_folder("notes/jo-nguyen", "jo-nguyen"), Path("notes/jo-nguyen"))
        self.assertEqual(self.mod.output_folder("notes/Jo-Nguyen", "jo-nguyen"), Path("notes/Jo-Nguyen"))

    def test_default(self):
        self.assertEqual(self.mod.output_folder(None, "jo", cwd=Path("w")),
                         Path("w") / "trustpager-work" / "call-prep" / "jo")

    def test_scaffold_headings(self):
        text = "\n".join(self.mod.BRIEF_SCAFFOLD)
        for heading in ("### Verified facts", "### Unknown: do not assume", "### Next move: intent and angle"):
            self.assertIn(heading, text)


class QuoteIntoJob(unittest.TestCase):
    def setUp(self):
        self.mod = load("turn-quote-into-job")

    def test_coerce(self):
        c = self.mod.coerce
        self.assertEqual(c("$25,000", "number", None, "Budget"), 25000)
        self.assertIs(c("yes", "checkbox", None, "SMSF"), True)
        self.assertEqual(c("cash", "dropdown", ["Cash", "Applying"], "Finance"), "Cash")
        self.assertEqual(c("a, b", "multiselect", ["A", "B"], "Codes"), ["A", "B"])
        self.assertEqual(c("2026-12-20", "datetime", None, "Due"), "2026-12-20")
        for args in (("x", "number"), ("maybe", "checkbox"), ("2026/12/20", "date"), ("ftp://x", "url"),
                     ("1", "table")):
            with self.assertRaises(BOSError):
                c(args[0], args[1], None, "F")
        with self.assertRaises(BOSError):
            c("Loan", "dropdown", ["Cash"], "Finance")

    def test_plan_fields_by_label_or_key(self):
        defs = [{"id": "budget", "label": "Budget (AUD)", "type": "number"},
                {"id": "smsf", "label": "SMSF", "type": "checkbox"}]
        out = self.mod.plan_fields([("budget (aud)", "10"), ("smsf", "no")], defs, {"budget": 10})
        self.assertEqual([(f["id"], f["value"], f["action"]) for f in out],
                         [("budget", 10, "unchanged"), ("smsf", False, "set")])
        with self.assertRaises(BOSError):
            self.mod.plan_fields([("Nope", "1")], defs, {})

    def test_find_carrier(self):
        cat = [{"id": "p1", "name": "Custom Item", "sku": ""}, {"id": "p2", "name": "Tiles", "sku": "T1"}]
        self.assertEqual(self.mod.find_carrier(cat, None)["id"], "p1")
        self.assertEqual(self.mod.find_carrier(cat, "T1")["id"], "p2")
        self.assertTrue(self.mod.find_carrier(cat[1:], None)["create"])
        with self.assertRaises(BOSError):
            self.mod.find_carrier(cat, "nothing")

    def test_custom_line_matches_existing_by_text(self):
        line = {"n": 1, "custom": True, "custom_text": "Skip bin", "quantity": 1.0, "price": 400.0,
                "discount_percent": None, "problems": [], "product": None}
        existing = [{"id": "dp-1", "product_id": "p1", "quantity": 1, "unit_price": 400,
                     "details": {"invoice_description": "skip bin"}}]
        left = self.mod.diff_with_existing([line], existing, "p1")
        self.assertEqual((line["action"], line["existing_id"], left), ("unchanged", "dp-1", []))
        line2 = dict(line, custom_text="Scaffold")
        self.mod.diff_with_existing([line2], existing, "p1")
        self.assertEqual(line2["action"], "custom line")

    def _wos(self):
        return [{"title": t, "keys": [t], "line_numbers": [], "assignee_ids": [], "settings": {},
                 "depends_on": [], "data_extra": {}} for t in ("Plumbing", "Tiling")]

    def _args(self, **kw):
        base = {"assign": None, "assign_to": None, "wo": None}
        base.update(kw)
        return SimpleNamespace(**base)

    def test_wo_details(self):
        wos = self._wos()
        fields = [{"slug": "priority", "label": "Priority", "type": "select", "options": ["Low", "High"]}]
        statuses = [{"id": "s1", "label": "Scheduled"}]
        self.mod.apply_wo_details(self._args(wo=["Plumbing:due=2026-12-20", "Plumbing:priority=high",
                                                 "Tiling:depends_on=Plumbing", "Tiling:status=scheduled",
                                                 "Tiling:time=07:30"]),
                                  wos, fields, statuses, [], [])
        self.assertEqual(wos[0]["settings"], {"end_date": "2026-12-20"})
        self.assertEqual(wos[0]["data_extra"], {"priority": "High"})
        self.assertEqual(wos[1]["depends_on"], ["Plumbing"])
        self.assertEqual(wos[1]["status_override"]["id"], "s1")
        self.assertEqual(wos[1]["settings"], {"schedule_time": "07:30"})

    def test_wo_detail_errors(self):
        for bad in (["Nope:due=2026-12-20"], ["Plumbing:due=20/12/2026"], ["Plumbing:colour=red"],
                    ["Plumbing:depends_on=Plumbing"], ["Plumbing:depends_on=Painting"], ["Plumbing due"],
                    ["Plumbing:depends_on=Tiling", "Tiling:depends_on=Plumbing"]):
            with self.assertRaises(BOSError, msg=str(bad)):
                self.mod.apply_wo_details(self._args(wo=bad), self._wos(), [], [], [], [])

    def test_assign_by_title_and_default(self):
        wos = self._wos()
        uid = "11111111-1111-4111-8111-111111111111"
        other = "22222222-2222-4222-8222-222222222222"
        self.mod.load_users = lambda: [{"user_id": uid, "users": {"email": "sam@example.com", "full_name": "Sam"}}]
        self.mod.apply_wo_details(self._args(assign_to=other, assign=["tiling=Sam@Example.com"]), wos, [], [], [], [])
        self.assertEqual(wos[0]["assignee_ids"], [other])
        self.assertEqual(wos[1]["assignee_ids"], [uid])
        with self.assertRaises(BOSError):
            self.mod.apply_wo_details(self._args(assign=["Painting=sam@example.com"]), self._wos(), [], [], [], [])
        with self.assertRaises(BOSError):
            self.mod.apply_wo_details(self._args(assign=["Tiling=nobody@example.com"]), self._wos(), [], [], [], [])


class PortalFile(unittest.TestCase):
    def setUp(self):
        self.mod = load("set-up-a-portal")

    def test_records_and_home_page(self):
        parsed = self.mod.parse_plain(
            "home page: Welcome <to> your hub.\n  Second paragraph.\n"
            "tab: Get started\n  form: Intake\n  booking page: Kickoff\n  page: How we work\n  page folder: Guides\n")
        self.assertEqual(parsed["settings"]["home page"], "Welcome <to> your hub.\nSecond paragraph.")
        self.assertEqual([r["type"] for r in parsed["tabs"][0]["records"]],
                         ["form", "scheduler", "notepad", "notepad_folder"])
        self.assertEqual(self.mod.as_html("Welcome <to> your hub.\nSecond paragraph."),
                         "<p>Welcome &lt;to&gt; your hub.</p><p>Second paragraph.</p>")
        self.assertEqual(self.mod.as_html("<h2>Hi</h2>"), "<h2>Hi</h2>")

    def test_unknown_tab_line_refused(self):
        with self.assertRaises(BOSError):
            self.mod.parse_plain("tab: A\n  survey: x\n")

    def test_records_replace_only_record_sections(self):
        cfg = {"menus": [{"id": "tools", "label": "Tools", "sidebar": [
            {"type": "signing"}, {"type": "form", "ref": "old-form", "label": "Old"}]}]}
        changes = {"settings": {"home page": "Hello"}, "remove_tabs": [], "json_config": {}, "tabs": [
            {"label": "Tools", "sections": None, "text": None, "icon": None,
             "records": [{"type": "form", "ref": "new-form", "label": "Intake", "wanted": "Intake", "what": "form"}]}]}
        new, _top, said = self.mod.apply_changes(cfg, changes)
        self.assertEqual(new["menus"][0]["sidebar"], [{"type": "signing"},
                                                     {"type": "form", "ref": "new-form", "label": "Intake"}])
        self.assertEqual(new["home"], {"content": "<p>Hello</p>"})
        self.assertTrue(any("Tools" in x for x in said))

    def test_resolve_records(self):
        self.mod.paginate = lambda path, **kw: iter([
            {"id": "f1", "name": "Intake"}, {"id": "n1", "title": "How we work", "slug": "how", "is_public": False}])
        changes = {"tabs": [{"records": [{"type": "form", "wanted": "intake", "what": "form"},
                                         {"type": "notepad", "wanted": "How we work", "what": "page"}]}]}
        warnings = self.mod.resolve_records(changes)
        recs = changes["tabs"][0]["records"]
        self.assertEqual((recs[0]["ref"], recs[0]["label"]), ("f1", "Intake"))
        self.assertEqual((recs[1]["ref"], recs[1]["slug"]), ("n1", "how"))
        self.assertEqual(len(warnings), 1)


class PortalDesign(unittest.TestCase):
    def test_describe_overrides(self):
        design = {"menus": [{"id": "tools", "label": "Tools"}]}
        out = portal_design.describe_overrides({
            "home": {"$removed": True}, "welcome": {"headline": "Hi"},
            "menus": {"remove": ["tools"], "add": [{"id": "x", "label": "Extras"}], "order": ["x"]}}, design)
        self.assertEqual(out, ["removes the design's home page", "its own welcome message: headline \"Hi\"",
                               "adds tab(s): Extras", "removes the design's tab(s): Tools",
                               "puts the tabs in its own order"])
        self.assertEqual(portal_design.describe_overrides({}), [])

    def test_stale_overrides_left_out(self):
        # After a template edit the platform keeps the old record until the portal is written:
        # a key that now matches the design is not an own change.
        design = {"home": {"content": "x"}, "welcome": {"headline": "Design"}}
        current = {"home": {"content": "x"}, "welcome": {"headline": "Mine"}}
        out = portal_design.describe_overrides({"home": {"content": "x"}, "welcome": {"headline": "Mine"}},
                                               design, current)
        self.assertEqual(out, ["its own welcome message: headline \"Mine\""])

    def test_doubled_tabs(self):
        mod = load("set-up-a-portal")
        portals = [{"name": "A", "config": {"menus": [{"id": "x", "label": "X"}, {"id": "x", "label": "X"}]}},
                   {"name": "B", "config": {"menus": [{"id": "x"}, {"id": "y"}]}}]
        self.assertEqual(mod.doubled_tabs(portals), {"A": ["X"]})

    def test_with_design_keeps_the_rest(self):
        target = {"anchor": {"id": "a"}, "dataSharing": {"x": 1}, "home": {"content": "old"}, "overrides": {"y": 1},
                  "welcome": {"headline": "old"}}
        out = portal_design.with_design(target, {"welcome": {"headline": "new"}, "menus": []})
        self.assertEqual(out, {"anchor": {"id": "a"}, "dataSharing": {"x": 1}, "welcome": {"headline": "new"},
                               "menus": []})

    def test_design_changes(self):
        before = {"menus": [{"id": "a", "label": "A"}], "welcome": {"headline": "x"}}
        after = {"menus": [{"id": "a", "label": "A"}, {"id": "b", "label": "B"}], "home": {"content": "h"}}
        self.assertEqual(portal_design.design_changes(before, after),
                         ["tabs: adds B", "the home page is added", "the welcome message is removed"])
        self.assertEqual(portal_design.design_changes(before, before), [])


class WrapUpFile(unittest.TestCase):
    def test_markdown_keeps_paragraphs_and_lists_open_work_orders(self):
        fixture = json.loads((REPO / "skills" / "wrap-up-a-call" / "test-fixture.json").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as tmp:
            fixture["args"] = [a for a in fixture["args"] if a != "--json"] + ["--out", tmp]
            fx = Path(tmp) / "fixture.json"
            fx.write_text(json.dumps(fixture), encoding="utf-8")
            env = dict(os.environ, BOS_OFFLINE="1")
            r = subprocess.run([sys.executable, str(REPO / "tools" / "test-skill.py"), "wrap-up-a-call",
                                "--fixture", str(fx)], capture_output=True, text=True, env=env, cwd=tmp)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            files = list(Path(tmp).glob("*/wrapup-*.md"))
            self.assertEqual(len(files), 1)
            md = files[0].read_text(encoding="utf-8")
        self.assertIn("> Tuesday works.\n>\n> Gate code is 1234.\n> Park on the street.", md)
        self.assertIn("> See you Tuesday at 9.", md)
        self.assertIn("## Open work orders (for proposed work order updates)", md)
        self.assertIn("**Measure up**", md)
        self.assertNotIn("Site visit", md)
        self.assertIn("### Proposed work order updates", md)


if __name__ == "__main__":
    unittest.main()
