import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from smtping import Smtping, band  # noqa: E402


class BandTest(unittest.TestCase):
    """The band of the API wins; the status is only the fallback."""

    def client(self, body):
        c = Smtping("k")
        self.addCleanup(c.close)
        c.request = lambda *a, **k: body
        return c

    def test_single(self):
        for given, want in (("judgement", "judgement"), (None, "safe"), ("other", "safe")):
            r = self.client({"email": "a@b.co", "status": "valid", "band": given}).verify("a@b.co")
            self.assertEqual(r["band"], want)

    def test_bulk(self):
        rows = self.client([{"status": "valid", "band": "judgement"}, {"status": "no_reply"}]).bulk.results("j")
        self.assertEqual([r["band"] for r in rows], ["judgement", "avoid"])

    def test_old_list_with_the_retired_status(self):
        old = [{"status": "valid_catchall", "band": "safe"}, {"status": "valid_catchall"}, {"status": "valid_catchall", "band": "judgement"}]
        rows = self.client(old).bulk.results("j")
        self.assertEqual([(r["status"], r["band"]) for r in rows], [("valid_catchall", "safe"), ("valid_catchall", "safe"), ("valid_catchall", "judgement")])

    def test_catch_all_facts(self):
        facts = {"email": "a@example.com", "status": "valid", "band": "safe", "catchAllDomain": "yes", "catchAllResolved": True}
        rows = self.client([facts, {"email": "b@example.com", "status": "valid"}]).bulk.results("j")
        self.assertEqual(rows[0], facts)
        self.assertNotIn("catchAllDomain", rows[1])
        self.assertNotIn("catchAllResolved", rows[1])

    def test_fallback(self):
        self.assertEqual([band(s) for s in ("valid", "no_reply", "catchall", "risky_legacy", "risky", "a_future_status", "valid_catchall")], ["safe", "avoid", "judgement", "judgement", "judgement", "judgement", "safe"])


if __name__ == "__main__":
    unittest.main()
