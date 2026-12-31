import asyncio
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import httpx  # noqa: E402

from smtping import AsyncSmtping, Smtping, SmtpingError  # noqa: E402

LOST = [httpx.ReadTimeout, httpx.WriteTimeout, httpx.ReadError, httpx.RemoteProtocolError, 500, 502, 504]
SAFE = [429, 503, httpx.ConnectError, httpx.ConnectTimeout]


class NoDoubleTest(unittest.TestCase):
    """A list is created, and a check charged, once at most: the fake API counts what it receives."""

    @classmethod
    def setUpClass(cls):
        cls.sync_client = Smtping("k", max_retries=2)
        cls.async_client = AsyncSmtping("k", max_retries=2)

    def setUp(self):
        for name in ("time.sleep", "smtping._client._backoff", "smtping._client._retry_after"):
            p = mock.patch(name, return_value=0)
            p.start()
            self.addCleanup(p.stop)

    def count(self, how, call):
        seen = []

        def answer(request):
            seen.append(request.method)
            if isinstance(how, int):
                return httpx.Response(how, json={"error": "x"})
            raise how("lost", request=request)

        c, a = self.sync_client, self.async_client
        # verify=False: no certificates to load, nothing is sent.
        c._http = httpx.Client(base_url=c.base_url, transport=httpx.MockTransport(answer), verify=False)
        a._http = httpx.AsyncClient(base_url=a.base_url, transport=httpx.MockTransport(answer), verify=False)
        with self.assertRaises(SmtpingError):
            call(c)

        async def run():
            await call(a)

        sync = len(seen)
        with self.assertRaises(SmtpingError):
            asyncio.run(run())
        self.assertEqual(len(seen), 2 * sync)
        return sync

    def test_never_sent_twice_after_a_lost_answer(self):
        for how in LOST:
            with self.subTest(how=how):
                self.assertEqual(self.count(how, lambda c: c.bulk.create(["ann@example.com"])), 1)
                self.assertEqual(self.count(how, lambda c: c.verify("ann@example.com")), 1)
                self.assertEqual(self.count(how, lambda c: c.bulk.get("j")), 3)

    def test_sent_again_when_nothing_was_done(self):
        for how in SAFE:
            with self.subTest(how=how):
                self.assertEqual(self.count(how, lambda c: c.bulk.create(["ann@example.com"])), 3)


if __name__ == "__main__":
    unittest.main()
