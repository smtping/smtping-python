import asyncio
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import httpx  # noqa: E402

from smtping import AsyncSmtping, Smtping, ValidationError  # noqa: E402

ITEM = {
    "jobId": "job-1",
    "status": "Processing",
    "progress": 40,
    "processedEmails": 400,
    "totalEmails": 1000,
    "remainingEmails": 600,
    "queuePosition": None,
    "source": "mcp",
    "fileName": None,
    "createdAt": "2026-12-10T09:00:00Z",
    "startedAt": "2026-12-10T09:00:05Z",
    "finishedAt": None,
    "errorMessage": None,
}
PAGE = {"page": 1, "pageSize": 20, "totalCount": 1, "totalPages": 1, "items": [ITEM]}
# What the SDK returns: each item gets cancelled (False when the API leaves it out).
PAGE_OUT = {**PAGE, "items": [{**ITEM, "cancelled": False}]}
STATUS = {
    **ITEM,
    "summary": {"valid": 300, "invalid": 50, "risky": 50, "unknown": 0, "avoid": 50, "safe": 300, "judgement": 50,
                "riskyBreakdown": {"catchall": 30, "riskyLegacy": 10, "riskyVerdict": 10},
                "catchAllResolvedValid": 168, "catchAllResolvedInvalid": 0},
}


class _Recorder:
    def __init__(self, body):
        self.calls = []
        self.body = body

    def __call__(self, request):
        self.calls.append((request.method, request.url.path, dict(request.url.params)))
        return httpx.Response(200, json=self.body)


class SyncTest(unittest.TestCase):
    def client(self, body):
        rec = _Recorder(body)
        c = Smtping("k", base_url="https://api.test/api/v1", max_retries=0)
        c._http.close()
        c._http = httpx.Client(base_url=c.base_url, headers=c._headers, transport=httpx.MockTransport(rec))
        self.addCleanup(c.close)
        return c, rec

    def test_list_defaults_no_status(self):
        c, rec = self.client(PAGE)
        c.list_bulk_jobs()
        self.assertEqual(rec.calls, [("GET", "/api/v1/verify/bulk", {"page": "1", "pageSize": "20"})])

    def test_list_with_status_and_paging(self):
        c, rec = self.client(PAGE)
        c.list_bulk_jobs(status="running", page=2, page_size=50)
        self.assertEqual(
            rec.calls, [("GET", "/api/v1/verify/bulk", {"status": "running", "page": "2", "pageSize": "50"})]
        )

    def test_bulk_list_helper(self):
        c, rec = self.client(PAGE)
        r = c.bulk.list("queued")
        self.assertEqual(rec.calls, [("GET", "/api/v1/verify/bulk", {"status": "queued", "page": "1", "pageSize": "20"})])
        self.assertEqual(r, PAGE_OUT)

    def test_bulk_list_preparing(self):
        c, rec = self.client(PAGE)
        c.list_bulk_jobs(status="preparing")
        self.assertEqual(rec.calls, [("GET", "/api/v1/verify/bulk", {"status": "preparing", "page": "1", "pageSize": "20"})])

    def test_list_parses_page(self):
        c, _ = self.client(PAGE)
        r = c.list_bulk_jobs()
        self.assertEqual((r["totalCount"], r["totalPages"]), (1, 1))
        job = r["items"][0]
        self.assertEqual((job["processedEmails"], job["totalEmails"], job["remainingEmails"]), (400, 1000, 600))
        self.assertEqual(job["source"], "mcp")
        self.assertIsNone(job["queuePosition"])
        self.assertIsNone(job["fileName"])
        self.assertNotIn("summary", job)

    def test_bad_values_raise_without_http(self):
        c, rec = self.client(PAGE)
        for kw in ({"status": "done"}, {"status": ""}, {"page": 0}, {"page_size": 0}, {"page_size": 101}):
            with self.assertRaises(ValidationError):
                c.list_bulk_jobs(**kw)
        with self.assertRaises(ValidationError):
            c.bulk.list("Processing")
        self.assertEqual(rec.calls, [])

    def test_status_new_fields(self):
        body = {**STATUS, "status": "Preparing", "queuePosition": 2, "source": "dashboard", "fileName": "leads.csv",
                "startedAt": None, "processedEmails": 0, "remainingEmails": 1000}
        c, rec = self.client(body)
        st = c.bulk.get("job-1")
        self.assertEqual(rec.calls, [("GET", "/api/v1/verify/bulk/job-1", {})])
        self.assertEqual(st["queuePosition"], 2)
        self.assertEqual(st["fileName"], "leads.csv")
        self.assertEqual(st["source"], "dashboard")
        self.assertIsNone(st["startedAt"])
        self.assertEqual(st["remainingEmails"], 1000)

    def test_status_older_job_nulls(self):
        body = {**STATUS, "totalEmails": None, "remainingEmails": None, "source": "api", "startedAt": None}
        c, _ = self.client(body)
        st = c.bulk.get("job-1")
        self.assertIsNone(st["totalEmails"])
        self.assertIsNone(st["remainingEmails"])
        self.assertEqual(st["summary"]["valid"], 300)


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

    def test_list(self):
        r, rec = self.run_with(PAGE, lambda c: c.list_bulk_jobs())
        self.assertEqual(r, PAGE_OUT)
        self.assertEqual(rec.calls, [("GET", "/api/v1/verify/bulk", {"page": "1", "pageSize": "20"})])

    def test_bulk_list_helper(self):
        _, rec = self.run_with(PAGE, lambda c: c.bulk.list(status="failed", page=3, page_size=5))
        self.assertEqual(rec.calls, [("GET", "/api/v1/verify/bulk", {"status": "failed", "page": "3", "pageSize": "5"})])

    def test_bad_status_raises_without_http(self):
        async def bad(c):
            with self.assertRaises(ValidationError):
                await c.list_bulk_jobs(status="done")

        _, rec = self.run_with(PAGE, bad)
        self.assertEqual(rec.calls, [])


if __name__ == "__main__":
    unittest.main()
