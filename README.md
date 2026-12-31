# SMTPing for Python

Official Python SDK for the [SMTPing](https://smtping.com) email verification API.

- Sync and async clients, Python 3.8+
- Type hints included
- Automatic retries that never create the same list, or charge the same check, twice
- Bulk jobs up to 100,000 addresses, with polling built in

## Install

```bash
pip install smtping
```

Create an API key in the [SMTPing dashboard](https://app.smtping.com). Pass it to the client or set `SMTPING_API_KEY`.

## Verify one address

```python
from smtping import Smtping

client = Smtping()  # reads SMTPING_API_KEY, or Smtping("sk_live_...")

r = client.verify("jane@example.com")
print(r["status"], r["band"])  # valid safe
```

Every result carries a `band` field for simple routing:

| band | statuses | action |
| --- | --- | --- |
| `safe` | valid, alias | send |
| `avoid` | invalid, spamtrap, disposable, blacklisted, complainer, spambot, inbox_full | remove |
| `judgement` | catchall, risky, risky_legacy, unknown, role and others | your call |

The band comes from the API. If a response has none, it is derived from the status.

Three statuses that are easy to mix up:

- `catchall`: The domain accepts every address and this one could not be confirmed. Send carefully, in small batches.
- `risky`: We checked this address, but nothing proves that the mailbox exists or not. Send only to people who opened or clicked recently, in small batches. Charged like every verdict. Only unknown is free.
- `unknown`: We could not check this address this time, for example because its DNS did not answer. Unknown is free: check it again later.

New statuses can be added later. One your version does not know is passed through as is, with the band of the API.

In the `summary` of a bulk job, `risky` is the total of every address that is not valid, invalid or unknown. The `risky` status alone is counted in `riskyBreakdown.riskyVerdict`, and is already part of that total: do not add the two.

### Catch-all domains

A catch-all domain accepts every address, so most checkers stop there. SMTPing still gives many of these addresses a clear answer, valid or invalid: we call them catch-all resolved. The ones that stay `catchall` could not be confirmed.

```python
r = client.verify("jane@example.com")
if r.get("catchAllDomain") is not None:
    print(r["catchAllDomain"], r.get("catchAllResolved"))  # yes True
```

- `catchAllDomain`: `yes`, `no` or `unknown`. The domain's mail server accepts every address.
- `catchAllResolved`: true when the domain is catch-all and the address still got a clear verdict, valid or invalid. Otherwise false.
- `summary.catchAllResolvedValid` and `summary.catchAllResolvedInvalid`: how many addresses of a bulk job are catch-all resolved. They are already part of the valid and invalid counts: do not add them to a total.

All of them are missing or `None` for old results, and the two counts also while a list runs. That means "not known", not "no" and not 0.

## Verify a list

Small lists with parallel single calls:

```python
rows = client.verify_many(["a@example.com", "b@example.com"], concurrency=5)
```

Large lists as one bulk job:

```python
job = client.bulk.create(emails)            # {"jobId": ..., "status": ...}
rows = client.bulk.wait(job["jobId"], on_progress=lambda s: print(s.get("processedEmails")))

# or in one call
rows = client.bulk.run(emails)
sendable = [r for r in rows if r["band"] == "safe"]
```

Check a job later with `client.bulk.get(job_id)` and `client.bulk.results(job_id)`.

## Bulk progress / list jobs

Lost the job id, or the list was started from the dashboard or an integration? List the account's jobs, newest first:

```python
page = client.list_bulk_jobs(status="running")  # or client.bulk.list("running")
for job in page["items"]:
    print(job["jobId"], job["source"], job["fileName"])
    print(f'{job["processedEmails"]} / {job["totalEmails"]} done, {job["remainingEmails"]} left')
```

`status` is optional: `running`, `preparing`, `succeeded` or `failed` (another value raises `ValidationError`). `queued` is still accepted as an old name for `preparing`, but it is deprecated. Pages use `page` (from 1) and `page_size` (1 to 100, default 20); the response also has `totalCount` and `totalPages`.

`client.bulk.get(job_id)` returns the same fields plus `summary`. While the job is processing, `summary` holds the counts so far; once it has succeeded, the final counts. A job's `status` is `Preparing` (waiting to start), `Paused`, `Processing`, `Succeeded` or `Failed`. `queuePosition` is set only while the job is Preparing (1 means next to start). For a failed job, `errorMessage` is a plain sentence you can show to your customer. `totalEmails` and `remainingEmails` are `None` for older jobs, and `fileName` is `None` for API jobs.

## Cancel a bulk job

```python
r = client.cancel_bulk_job(job_id)  # or client.bulk.cancel(job_id)
print(r["status"], r["cancelled"], r["message"])
```

What is spent stays spent. A job that never started closes at once with no charge. A running job delivers the addresses already checked (charged) and returns the rest as unknown (free). Calling it again gives the same answer. A job that has already finished raises `SmtpingError` with `status` 409 and `body["code"] == "already_finished"`. A team member without the admin role raises `AuthenticationError` (a `SmtpingError`) with `status` 403 and `body["code"] == "team_role_forbidden"`. `client.bulk.get(job_id)` and each item of `list_bulk_jobs` carry `cancelled` (`False` for a job that finished in full).

## Threat list checks

```python
client.check("spamtrap", "jane@example.com")
# also: "disposable", "spambot", "complainer"
```

## Offline check

Checks one address against the threat lists and earlier verdicts, without an SMTP connection.

```python
r = client.verify_offline("jane@example.com")
print(r["status"], r["reasons"], r["source"])  # reject ['spamtrap'] lists
```

`status` is `reject`, an earlier verdict (with `verifiedAt`), or `unknown`. Credits: 1 for a reject or an earlier verdict, 0 for unknown.

## Catch-all check

Pass a domain, or an email (only its domain is checked).

```python
r = client.check_catchall("example.com")
print(r["result"], r["matched"])  # catchall True
```

`result` is `catchall`, `not_catchall` or `unknown`. Credits: 1 for a new answer, 0 when cached or unknown.

The responses of `verify_offline` and `check_catchall` are returned as the API sends them, without a `band` field. Both methods also exist on `AsyncSmtping`.

## Credits

```python
print(client.credits()["remaining"])
```

## Async

```python
import asyncio
from smtping import AsyncSmtping

async def main():
    async with AsyncSmtping() as client:
        r = await client.verify("jane@example.com")
        rows = await client.bulk.run(["a@example.com", "b@example.com"])

asyncio.run(main())
```

## Errors

```python
from smtping import InsufficientCreditsError, RateLimitError, SmtpingError

try:
    client.verify("jane@example.com")
except InsufficientCreditsError:
    ...  # top up
except SmtpingError as e:
    print(e.status, e.message)
```

Classes: `SmtpingError` (base, with `status` and `body`), `AuthenticationError`, `InsufficientCreditsError`, `RateLimitError`, `ValidationError`, `JobFailedError`, `TimeoutError`.

## Options

| option | default | |
| --- | --- | --- |
| `api_key` | `SMTPING_API_KEY` | required |
| `base_url` | `https://api.smtping.com/api/v1` | |
| `timeout` | `60.0` | seconds per request |
| `max_retries` | `3` | 429 and 503; for reads also network errors and every 5xx |

## Command line

A CLI ships with the Node package: `npx @smtping/sdk verify jane@example.com`. See the [docs](https://smtping.com/docs#sdks).

## Links

- [API documentation](https://smtping.com/docs)
- [Pricing](https://smtping.com/pricing)
- Support: support@smtping.com

MIT License
