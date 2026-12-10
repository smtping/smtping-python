import asyncio
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import httpx  # noqa: E402

from smtping import AsyncSmtping, Smtping, SmtpingError, ValidationError  # noqa: E402

CANCEL = {"jobId": "job-1", "status": "Processing", "cancelled": True, "message": "Stopping at the next stop point."}
FINISHED = {"code": "already_finished", "error": "This job has already finished.", "status": "Succeeded"}


class _Recorder:
    def __init__(self, code, body):
        self.calls = []
        self.code = code
        self.body = body

    def __call__(self, request):
        self.calls.append((request.method, request.url.path, request.content))
        return httpx.Response(self.code, json=self.body)


class SyncTest(unittest.TestCase):
    def client(self, code, body):
        rec = _Recorder(code, body)
        c = Smtping("k", base_url="https://api.test/api/v1", max_retries=0)
        c._http.close()
        c._http = httpx.Client(base_url=c.base_url, headers=c._headers, transport=httpx.MockTransport(rec))
        self.addCleanup(c.close)
        return c, rec

    def test_cancel_posts_and_parses(self):
        c, rec = self.client(202, CANCEL)
        r = c.cancel_bulk_job("job-1")
        self.assertEqual(rec.calls, [("POST", "/api/v1/verify/bulk/job-1/cancel", b"")])
        self.assertEqual(r, CANCEL)
        self.assertTrue(r["cancelled"])

    def test_bulk_cancel_helper(self):
        c, rec = self.client(202, {**CANCEL, "status": "Failed"})
        r = c.bulk.cancel("job-1")
        self.assertEqual(rec.calls, [("POST", "/api/v1/verify/bulk/job-1/cancel", b"")])
        self.assertEqual(r["status"], "Failed")

    def test_cancel_already_finished(self):
        c, _ = self.client(409, FINISHED)
        with self.assertRaises(SmtpingError) as ctx:
            c.cancel_bulk_job("job-1")
        self.assertEqual(ctx.exception.status, 409)
        self.assertEqual(ctx.exception.body["code"], "already_finished")
        self.assertEqual(ctx.exception.message, "This job has already finished.")

    def test_cancel_empty_id_raises_without_http(self):
        c, rec = self.client(202, CANCEL)
        with self.assertRaises(ValidationError):
            c.cancel_bulk_job("")
        self.assertEqual(rec.calls, [])

    def test_cancelled_field_on_status_and_list(self):
        c, _ = self.client(200, {"jobId": "job-1", "status": "Succeeded", "cancelled": True})
        self.assertTrue(c.bulk.get("job-1")["cancelled"])
        c, _ = self.client(200, {"jobId": "job-1", "status": "Succeeded"})
        self.assertFalse(c.bulk.get("job-1")["cancelled"])
        page = {"page": 1, "pageSize": 20, "totalCount": 2, "totalPages": 1,
                "items": [{"jobId": "a", "cancelled": True}, {"jobId": "b"}]}
        c, _ = self.client(200, page)
        items = c.list_bulk_jobs()["items"]
        self.assertEqual([x["cancelled"] for x in items], [True, False])


class AsyncTest(unittest.TestCase):
    def run_with(self, code, body, fn):
        rec = _Recorder(code, body)

        async def go():
            c = AsyncSmtping("k", base_url="https://api.test/api/v1", max_retries=0)
            await c._http.aclose()
            c._http = httpx.AsyncClient(base_url=c.base_url, headers=c._headers, transport=httpx.MockTransport(rec))
            try:
                return await fn(c)
            finally:
                await c.aclose()

        return asyncio.run(go()), rec

    def test_cancel(self):
        r, rec = self.run_with(202, CANCEL, lambda c: c.bulk.cancel("job-1"))
        self.assertEqual(rec.calls, [("POST", "/api/v1/verify/bulk/job-1/cancel", b"")])
        self.assertTrue(r["cancelled"])

    def test_cancel_already_finished(self):
        async def bad(c):
            with self.assertRaises(SmtpingError) as ctx:
                await c.cancel_bulk_job("job-1")
            self.assertEqual(ctx.exception.status, 409)

        self.run_with(409, FINISHED, bad)


if __name__ == "__main__":
    unittest.main()
