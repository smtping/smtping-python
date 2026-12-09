import asyncio
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import httpx  # noqa: E402

from smtping import AsyncSmtping, InsufficientCreditsError, Smtping, ValidationError  # noqa: E402

OFFLINE = {
    "email": "jane@example.com",
    "domain": "example.com",
    "status": "unknown",
    "reasons": [],
    "source": None,
    "verifiedAt": None,
    "creditsCharged": 0,
    "remainingCredits": 41,
}
CATCHALL = {
    "domain": "example.com",
    "check": "catchall",
    "result": "catchall",
    "matched": True,
    "source": "smtp-probe",
    "checkedAt": "2026-12-09T10:00:00Z",
    "creditsCharged": 1,
    "remainingCredits": 40,
}


class _Recorder:
    def __init__(self, body, status=200):
        self.calls = []
        self.body = body
        self.status = status

    def __call__(self, request):
        self.calls.append((request.method, request.url.path, json.loads(request.content or b"null")))
        return httpx.Response(self.status, json=self.body)


class SyncTest(unittest.TestCase):
    def client(self, body, status=200):
        rec = _Recorder(body, status)
        c = Smtping("k", base_url="https://api.test/api/v1", max_retries=0)
        c._http.close()
        c._http = httpx.Client(base_url=c.base_url, headers=c._headers, transport=httpx.MockTransport(rec))
        self.addCleanup(c.close)
        return c, rec

    def test_offline_request(self):
        c, rec = self.client(OFFLINE)
        c.verify_offline("  jane@example.com ")
        self.assertEqual(rec.calls, [("POST", "/api/v1/verify/offline", {"email": "jane@example.com"})])

    def test_offline_response_unchanged(self):
        c, _ = self.client(OFFLINE)
        r = c.verify_offline("jane@example.com")
        self.assertEqual(r, OFFLINE)
        self.assertIsNone(r["verifiedAt"])
        self.assertNotIn("band", r)

    def test_offline_reject(self):
        body = {**OFFLINE, "status": "reject", "reasons": ["spamtrap", "role"], "source": "lists", "creditsCharged": 1}
        c, _ = self.client(body)
        self.assertEqual(c.verify_offline("jane@example.com"), body)

    def test_catchall_domain(self):
        c, rec = self.client(CATCHALL)
        c.check_catchall(" example.com ")
        self.assertEqual(rec.calls, [("POST", "/api/v1/checks/catchall", {"domain": "example.com"})])

    def test_catchall_email(self):
        c, rec = self.client(CATCHALL)
        c.check_catchall("x@example.com")
        self.assertEqual(rec.calls, [("POST", "/api/v1/checks/catchall", {"email": "x@example.com"})])

    def test_catchall_response_unchanged(self):
        c, _ = self.client(CATCHALL)
        r = c.check_catchall("example.com")
        self.assertEqual(r, CATCHALL)
        self.assertNotIn("band", r)

    def test_empty_raises_without_http(self):
        c, rec = self.client(OFFLINE)
        for bad in ("", "   ", None):
            with self.assertRaises(ValidationError):
                c.verify_offline(bad)
            with self.assertRaises(ValidationError):
                c.check_catchall(bad)
        self.assertEqual(rec.calls, [])

    def test_402_uses_existing_errors(self):
        c, _ = self.client({"message": "No credits"}, status=402)
        with self.assertRaises(InsufficientCreditsError):
            c.verify_offline("jane@example.com")
        with self.assertRaises(InsufficientCreditsError):
            c.check_catchall("example.com")


class AsyncTest(unittest.TestCase):
    def run_with(self, body, fn):
        rec = _Recorder(body)

        async def go():
            c = AsyncSmtping("k", base_url="https://api.test/api/v1", max_retries=0)
            await c._http.aclose()
            c._http = httpx.AsyncClient(base_url=c.base_url, headers=c._headers, transport=httpx.MockTransport(rec))
            try:
                return await fn(c)
            finally:
                await c.aclose()

        return asyncio.run(go()), rec

    def test_offline(self):
        r, rec = self.run_with(OFFLINE, lambda c: c.verify_offline(" jane@example.com"))
        self.assertEqual(r, OFFLINE)
        self.assertEqual(rec.calls, [("POST", "/api/v1/verify/offline", {"email": "jane@example.com"})])

    def test_catchall(self):
        r, rec = self.run_with(CATCHALL, lambda c: c.check_catchall("example.com"))
        self.assertEqual(r, CATCHALL)
        r, rec2 = self.run_with(CATCHALL, lambda c: c.check_catchall("x@example.com"))
        self.assertEqual(rec.calls, [("POST", "/api/v1/checks/catchall", {"domain": "example.com"})])
        self.assertEqual(rec2.calls, [("POST", "/api/v1/checks/catchall", {"email": "x@example.com"})])

    def test_empty_raises_without_http(self):
        async def bad(c):
            with self.assertRaises(ValidationError):
                await c.verify_offline(" ")
            with self.assertRaises(ValidationError):
                await c.check_catchall("")

        _, rec = self.run_with(OFFLINE, bad)
        self.assertEqual(rec.calls, [])


if __name__ == "__main__":
    unittest.main()
