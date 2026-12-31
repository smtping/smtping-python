# Changelog

## 1.4.1

### Fixed

- A list is never created twice. After a cut connection, a timeout or a 500, 502 or 504 error, creating a list (and every request that uses pings) used to be sent again, although the API could already have received it. It is now sent again only when nothing was done: 429, 503, or no connection at all. Reads are retried as before.

## 1.4.0

### Added

- Verdict `risky`, in the `judgement` band: we checked this address, but nothing proves that the mailbox exists or not. Charged like every verdict. Only unknown is free.
- Two facts about catch-all domains on every result: `catchAllDomain` (`yes`, `no` or `unknown`) and `catchAllResolved` (true when the domain is catch-all and the address still got a clear verdict, valid or invalid).
- Their counts on a bulk job: `summary.catchAllResolvedValid` and `summary.catchAllResolvedInvalid`. They are already part of the valid and invalid counts.
- All of these are optional. They are absent for old results: that means "not known", never "no" or 0.

### Changed

- `unknown` now only means that we could not check the address this time, for example because its DNS did not answer. It stays free.
- `catchall` now means that the domain accepts every address and this one could not be confirmed.

### Retired

- Verdict `valid_catchall`: the API no longer returns it, and it is gone from the documentation. There are now 14 verdicts. Old lists that contain it are still read, in the `safe` band.
