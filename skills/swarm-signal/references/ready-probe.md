# Lean local readiness probe

ReadyProbe opens only an existing accepted RoutedReceiptLedger source via SQLite URI mode=ro plus query_only. It does not call a schema-writing constructor, pull, record a receipt, append a control journal, or wake a model. SQLite can create/update coordination sidecars (WAL shared-memory coordination) even for a read-only connection; no source logical rows are changed, and the live source is never opened with immutable=1. An unavailable source, replacement file, invalid manifests or malformed committed journal fail closed.

Each probe uses a committed read transaction and the accepted base/route projection. Stable repeated calls reuse the projection; any external SQLite data_version change rebuilds historical wire and detects corruption rather than relying only on a watermark. Read-boundary races receive bounded fresh retries, otherwise fail closed. Threads in one process are serialized; another process opens its own instance.

The exact response is three fields: cursor (committed base event high watermark), ready and warning. The cursor is advisory only; relevant unreceived facts remain ready even if the supplied cursor equals the high watermark. Nonself registered profile eligibility is the same topic/tag match and mandatory warning rule as the existing route ledger, and actual committed receipt identity suppresses already received facts. No claim text or raw source details are returned.

There is no new persistent scheduler overhead. An actual deployment/benchmark must count the canonical query and full response payload for every call, retries and actual prior route pull/delivery. This does not claim superiority over an equivalent existing observation adapter, remote model responsiveness, or zero-cost communication.
