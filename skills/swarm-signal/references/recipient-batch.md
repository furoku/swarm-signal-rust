# Optional trusted-host recipient review batch

When one trusted host already has an immutable signed audit snapshot and multiple independently authenticated read queries, use `recipient_batch.review_batch(data, keys, queries)` to amortize complete audit verification. The existing single-query API is unchanged. Pass a built-in list of at most 1000 five-argument tuples or lists: offer ID, authenticated recipient, separately trusted scope, host-pinned scope hash, evidence bytes in hex. Results are per-query advisory states, in input order; duplicate queries remain duplicate results.

The full signed prefix is audited even for zero queries; per-query scope/pin/owner/evidence checks are unchanged. No cross-call caching, no result or audit details sent to other recipients, no permission elevation, no automatic stop, no proof of peer presence, delivery, receipt, provider cost, or actual access. Do not share the operator keys or the batch inputs across recipients. The host must ensure the same snapshot is immutable for the duration of a batch; perform a new audit on a new snapshot or key set. Invalid batch structure raises ValueError before any result is returned.

This is an opt-in private preparation utility, not an endpoint ACL change, not a production migration, and not real 100-LLM capacity evidence.
