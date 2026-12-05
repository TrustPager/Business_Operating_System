"""Driver tests for drivers/trustpager — auth, catalog, secret registration.

These pin the behaviour Task 3 extracts out of tools/trustpager_api.py into the
TrustPager driver. They are vendor-specific (they live with the driver, not the
kernel) and fully offline: no network, no real key.

  (a) resolve_path("scheduling", path_contains="bookings") -> "scheduling/bookings"
      against an INLINE fixture catalog (the catalog cache is monkeypatched so
      no fetch fires).
  (b) get_api_key() returns $TRUSTPAGER_API_KEY when it is set.
  (c) importing/constructing the driver registers the tp_ secret pattern, so a
      tp_live_... key redacts.

Run:
    python -m unittest tests.test_trustpager_driver
"""

import os
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from drivers.trustpager import catalog as tp_catalog  # noqa: E402
from drivers.trustpager import auth as tp_auth  # noqa: E402
from kernel.runtime.redaction import redact  # noqa: E402

# Built from fragments on purpose so a real-looking key never appears as a
# contiguous literal (keeps tools/check-no-secrets.py honest).
REAL_LOOKING_KEY = "tp_live" + "_AbCdEf0123456789GhIjKlMnOp"  # not a real key

# A minimal catalog with the scheduling resource whose endpoint path matches a
# PATH_OVERRIDES key, so resolve_path exercises the override + ships the slash.
FIXTURE_CATALOG = {
    "resources": [
        {
            "id": "scheduling",
            "label": "Scheduling",
            "endpoints": [
                {"method": "GET", "path": "/scheduling-bookings"},
                {"method": "GET", "path": "/scheduling-availability"},
            ],
        }
    ]
}


class TestResolvePath(unittest.TestCase):
    def setUp(self):
        # Force the catalog offline: prime the in-process memo with the fixture
        # so get_catalog() never touches disk or network.
        self._saved_cache = tp_catalog._catalog_cache
        tp_catalog._catalog_cache = FIXTURE_CATALOG

    def tearDown(self):
        tp_catalog._catalog_cache = self._saved_cache

    def test_resolve_path_scheduling_bookings(self):
        # The fixture endpoint is the dashed docs-bug shape; PATH_OVERRIDES must
        # turn it into the slashed path the live API actually serves.
        self.assertEqual(
            tp_catalog.resolve_path("scheduling", path_contains="bookings"),
            "scheduling/bookings",
        )


class TestGetApiKey(unittest.TestCase):
    def test_env_var_wins(self):
        prev = os.environ.get("TRUSTPAGER_API_KEY")
        os.environ["TRUSTPAGER_API_KEY"] = REAL_LOOKING_KEY
        try:
            self.assertEqual(tp_auth.get_api_key(), REAL_LOOKING_KEY)
        finally:
            if prev is None:
                os.environ.pop("TRUSTPAGER_API_KEY", None)
            else:
                os.environ["TRUSTPAGER_API_KEY"] = prev


class TestSecretRegistration(unittest.TestCase):
    def test_importing_driver_registers_tp_pattern(self):
        # Importing drivers.trustpager constructs TP_CFG, whose
        # DriverConfig.__post_init__ registers the tp_ pattern. A real-looking
        # key must therefore redact.
        import drivers.trustpager  # noqa: F401  (import for the side effect)

        out = redact(f"leaked {REAL_LOOKING_KEY} here")
        self.assertNotIn(REAL_LOOKING_KEY, out)
        self.assertIn("REDACTED", out)

    def test_bare_prefix_not_redacted(self):
        # "your key starts with tp_live_" must NOT be redacted (the pattern needs
        # a real token after the prefix).
        text = "your key starts with tp_live_"
        self.assertEqual(redact(text), text)


class TestHomeRegion(unittest.TestCase):
    def test_every_call_asks_for_the_database_region(self):
        # Without this header the API runs near the caller (Singapore from the
        # Philippines) and each call takes about 3 seconds instead of 1.
        from drivers.trustpager import TP_CFG

        self.assertEqual((TP_CFG.extra_headers or {}).get("x-region"), "ap-southeast-2")


class TestRefusedBeforeRunning(unittest.TestCase):
    """Only the edge's busy refusal lets the kernel repeat a write."""

    CODE = "SUPABASE_EDGE_RUNTIME_SERVICE_DEGRADED"

    def setUp(self):
        from drivers.trustpager import TP_CFG, _refused_before_running
        self.cfg = TP_CFG
        self.check = _refused_before_running

    def test_wired_into_the_driver_config(self):
        self.assertIs(self.cfg.refused_before_running, self.check)

    def test_busy_refusal_in_the_header(self):
        self.assertTrue(self.check(503, {"sb-error-code": self.CODE}, b""))

    def test_busy_refusal_named_only_in_the_body(self):
        self.assertTrue(self.check(503, {}, ('{"code":"%s"}' % self.CODE).encode()))

    def test_any_other_503_may_have_run(self):
        self.assertFalse(self.check(503, {}, b'{"error":{"message":"store not connected"}}'))

    def test_other_server_errors_may_have_run(self):
        for code in (500, 502, 504):
            self.assertFalse(self.check(code, {"sb-error-code": self.CODE}, b""), code)


# A catalog with records inside records, the shape the two-id paths need.
NESTED_CATALOG = {
    "resources": [
        {
            "id": "auto-sequences",
            "endpoints": [
                {"method": "GET", "path": "/auto-sequences"},
                {"method": "GET", "path": "/auto-sequences/:queue_id"},
                {"method": "GET", "path": "/auto-sequences/:queue_id/steps"},
                {"method": "POST", "path": "/auto-sequences/:queue_id/steps"},
                {"method": "PATCH", "path": "/auto-sequences/:queue_id"},
                {"method": "PATCH", "path": "/auto-sequences/:queue_id/steps/:step_id"},
                {"method": "DELETE", "path": "/auto-sequences/:queue_id/steps/:step_id"},
            ],
        },
        {
            "id": "automations",
            "endpoints": [
                {"method": "GET", "path": "/automations/:automation_id"},
                {"method": "GET", "path": "/automations/:automation_id/actions"},
                {"method": "PATCH", "path": "/automations/:automation_id/actions/:action_id"},
                {"method": "GET", "path": "/automations/:automation_id/actions/:action_id/runs/:run_id"},
            ],
        },
        {
            "id": "contacts",
            "endpoints": [
                {"method": "GET", "path": "/contacts/:contact_id"},
                {"method": "GET", "path": "/contacts/:contact_id/deals"},
            ],
        },
    ]
}


class TestResolvePathWithTwoIds(unittest.TestCase):
    def setUp(self):
        self._saved_cache = tp_catalog._catalog_cache
        tp_catalog._catalog_cache = NESTED_CATALOG

    def tearDown(self):
        tp_catalog._catalog_cache = self._saved_cache

    def test_a_step_inside_a_sequence(self):
        for method in ("PATCH", "DELETE"):
            self.assertEqual(
                tp_catalog.resolve_path("auto-sequences", method, "get", path_contains="steps", ids=2),
                "auto-sequences/:queue_id/steps/:step_id", method)

    def test_an_action_inside_an_automation(self):
        self.assertEqual(
            tp_catalog.resolve_path("automations", "PATCH", "get", path_contains="actions", ids=2),
            "automations/:automation_id/actions/:action_id")

    def test_three_ids(self):
        self.assertEqual(
            tp_catalog.resolve_path("automations", "GET", "get", path_contains="runs", ids=3),
            "automations/:automation_id/actions/:action_id/runs/:run_id")

    def test_one_id_is_still_the_default(self):
        self.assertEqual(tp_catalog.resolve_path("auto-sequences", action="get"), "auto-sequences/:queue_id")
        self.assertEqual(
            tp_catalog.resolve_path("auto-sequences", "POST", "get", path_contains="steps"),
            "auto-sequences/:queue_id/steps")
        self.assertEqual(tp_catalog.resolve_path("contacts", action="get"), "contacts/:contact_id")

    def test_ids_only_with_get(self):
        from kernel.runtime.errors import BOSError
        with self.assertRaises(BOSError):
            tp_catalog.resolve_path("auto-sequences", "GET", "list", ids=2)
        with self.assertRaises(BOSError):
            tp_catalog.resolve_path("auto-sequences", "GET", "get", ids=0)

    def test_no_such_two_id_path(self):
        from kernel.runtime.errors import BOSError
        with self.assertRaises(BOSError) as ctx:
            tp_catalog.resolve_path("contacts", "GET", "get", ids=2)
        self.assertIn("2 ids", str(ctx.exception))

    def test_inspect_endpoint_takes_ids_too(self):
        info = tp_catalog.inspect_endpoint("auto-sequences", "DELETE", "get", path_contains="steps", ids=2)
        self.assertEqual(info["path"], "/auto-sequences/:queue_id/steps/:step_id")


class TestFillPath(unittest.TestCase):
    def test_fills_each_slot_in_order(self):
        self.assertEqual(
            tp_catalog.fill_path("auto-sequences/:queue_id/steps/:step_id", "q1", "s2"),
            "auto-sequences/q1/steps/s2")

    def test_quotes_ids(self):
        self.assertEqual(tp_catalog.fill_path("contacts/:contact_id", "a/b c"), "contacts/a%2Fb%20c")

    def test_wrong_count_or_empty_id_is_refused(self):
        from kernel.runtime.errors import BOSError
        with self.assertRaises(BOSError):
            tp_catalog.fill_path("auto-sequences/:queue_id/steps/:step_id", "q1")
        with self.assertRaises(BOSError):
            tp_catalog.fill_path("contacts/:contact_id", "a", "b")
        with self.assertRaises(BOSError):
            tp_catalog.fill_path("contacts/:contact_id", "  ")


class TestReadOnlyPosts(unittest.TestCase):
    def setUp(self):
        from drivers.trustpager import is_read_by_post
        self.check = is_read_by_post

    def test_reads_by_post(self):
        for path in ("reports/query", "/reports/count", "reports/find/", "email-campaigns/preview-audience",
                     "contacts/search"):
            self.assertTrue(self.check("POST", path), path)

    def test_writes_are_not_reads(self):
        for path in ("reports/send", "reports/research", "email-campaigns", "email-campaigns/c1/send",
                     "email-campaigns/c1/preview-audience", "x/reports/countdown"):
            self.assertFalse(self.check("POST", path), path)

    def test_query_string_or_fragment_never_counts(self):
        for path in ("reports/count?x=1", "reports/find#a", "contacts/search?delete=1"):
            self.assertFalse(self.check("POST", path), path)

    def test_only_post(self):
        self.assertFalse(self.check("PATCH", "reports/count"))
        self.assertFalse(self.check("DELETE", "contacts/search"))


class TestApprovalUrl(unittest.TestCase):
    def test_points_at_the_live_approvals_page(self):
        from drivers.trustpager import APPROVAL_URL, ApprovalPending
        self.assertEqual(APPROVAL_URL, "https://app.trustpager.com/work/approvals")
        self.assertEqual(ApprovalPending(approval_id="a1", body={}).approval_url, APPROVAL_URL)


class _Resp:
    def __init__(self, status, body):
        self.status, self._body = status, body

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class TestPutAndDelete(unittest.TestCase):
    """api_put / api_delete: journaled, refused when read only, ApprovalPending on a 202."""

    def setUp(self):
        import tempfile
        from kernel.runtime import journal, transport
        self.transport, self.journal = transport, journal
        self.tmp = tempfile.TemporaryDirectory()
        self._saved = (transport._http, journal.JOURNAL_DIR)
        journal.JOURNAL_DIR = Path(self.tmp.name)
        self._env = {k: os.environ.get(k) for k in ("BOS_OFFLINE", "TRUSTPAGER_API_KEY", "TRUSTPAGER_READ_ONLY",
                                                    "BOS_JOURNAL")}
        os.environ.pop("BOS_OFFLINE", None)
        os.environ.pop("TRUSTPAGER_READ_ONLY", None)
        os.environ.pop("BOS_JOURNAL", None)
        os.environ["TRUSTPAGER_API_KEY"] = REAL_LOOKING_KEY
        self.sent = []

    def tearDown(self):
        self.transport._http, self.journal.JOURNAL_DIR = self._saved
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self.tmp.cleanup()

    def _answer(self, status, body):
        def fake(req, timeout):
            self.sent.append((req.get_method(), req.full_url, req.data))
            return _Resp(status, body)
        self.transport._http = fake

    def _journal_lines(self):
        import json
        lines = []
        for f in Path(self.tmp.name).glob("*"):
            lines += [json.loads(l) for l in f.read_text(encoding="utf-8").splitlines() if l.strip()]
        return lines

    def test_put_sends_a_put_and_is_journaled(self):
        from drivers.trustpager import api_put
        self._answer(200, b'{"data": {"id": "p1"}}')
        out = api_put("opportunities/o1/proposal", body={"client": "Example"})
        self.assertEqual(out, {"data": {"id": "p1"}})
        self.assertEqual(self.sent[0][0], "PUT")
        self.assertTrue(self.sent[0][1].endswith("/opportunities/o1/proposal"))
        entries = self._journal_lines()
        self.assertEqual([(e.get("method"), e.get("status")) for e in entries], [("PUT", "ok")])

    def test_delete_sends_a_delete_and_is_journaled(self):
        from drivers.trustpager import api_delete
        self._answer(200, b'{"data": {"deleted": true}}')
        api_delete("auto-sequences/q1/steps/s1")
        self.assertEqual(self.sent[0][0], "DELETE")
        self.assertIsNone(self.sent[0][2])
        self.assertEqual([e.get("method") for e in self._journal_lines()], ["DELETE"])

    def test_a_202_is_approval_pending(self):
        from drivers.trustpager import APPROVAL_URL, ApprovalPending, api_delete, api_put
        for fn in (api_put, api_delete):
            self._answer(202, b'{"approval_id": "ap1"}')
            out = fn("tasks/t1")
            self.assertIsInstance(out, ApprovalPending)
            self.assertEqual(out.approval_id, "ap1")
            self.assertEqual(out.approval_url, APPROVAL_URL)
        self.assertEqual({e.get("status") for e in self._journal_lines()}, {"approval_pending"})

    def test_refused_in_a_read_only_run(self):
        from drivers.trustpager import api_delete, api_put
        from kernel.runtime.errors import BOSError
        os.environ["TRUSTPAGER_READ_ONLY"] = "1"
        self._answer(200, b"{}")
        for fn in (api_put, api_delete):
            with self.assertRaises(BOSError) as ctx:
                fn("tasks/t1")
            self.assertIn("read only", str(ctx.exception))
        self.assertEqual(self.sent, [])

    def test_read_only_run_still_allows_the_report_reads(self):
        from drivers.trustpager import api_post
        os.environ["TRUSTPAGER_READ_ONLY"] = "1"
        self._answer(200, b'{"data": {"total": 3}}')
        for path in ("reports/count", "reports/find", "email-campaigns/preview-audience"):
            api_post(path, body={})
        self.assertEqual([m for m, _u, _d in self.sent], ["POST", "POST", "POST"])


class TestApiTool(unittest.TestCase):
    """tools/api.py: PUT and DELETE are accepted and, like every write, need --confirm."""

    def _run(self, *argv):
        import subprocess
        env = {**os.environ, "BOS_OFFLINE": "1"}
        env.pop("TRUSTPAGER_READ_ONLY", None)
        return subprocess.run([sys.executable, str(REPO / "tools" / "api.py"), *argv],
                              capture_output=True, text=True, env=env, timeout=60)

    def test_put_and_delete_need_confirm(self):
        for method in ("PUT", "DELETE"):
            r = self._run(method, "tasks/t1")
            self.assertEqual(r.returncode, 2, r.stderr)
            self.assertIn("--confirm", r.stdout + r.stderr)

    def test_confirmed_delete_reaches_the_engine(self):
        # Offline, the engine refuses the network call: proof the DELETE got that far.
        r = self._run("DELETE", "tasks/t1", "--confirm")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("offline mode", r.stdout + r.stderr)
        self.assertIn("DELETE tasks/t1", r.stdout + r.stderr)

    def test_unknown_method_is_refused(self):
        r = self._run("TRACE", "tasks/t1")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("PUT or DELETE", r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
