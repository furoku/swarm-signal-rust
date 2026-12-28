# Compact receipt log (candidate B091)

The database contains one append-only chronological row per successful event.
Its stored canonical UTF-8 JSON object is `{"e":[kind,actor,sequence,t,...]}`.
The first t is Unix wall-clock milliseconds, subsequent t values are signed
millisecond offsets from the first event. Actor and sequence reconstruct event
ID as actor:sequence; cursor is the journal row number. No external dictionary
or hidden data channel is needed to decode event payloads.

- h: hypothesis text
- o: fact ID, topic, claim, evidence reference, unpadded URL-safe base64 SHA256,
  ordered parent cursors (offer cursor represents fact ID; receipt cursor
  represents receipt event ID).
- r: prior offer cursor (all exact fact fields reconstructed).
- a: prior receipt cursor, base64 artifact SHA256, change reference,
  1=adopted/0=rejected. Receipt binds recipient and exact fact ID.
- v: prior adoption cursor, boolean verdict, evidence reference. The supplied
  artifact SHA was checked against the referenced adoption before acceptance;
  the referenced immutable digest reconstructs it exactly.

SQLite transaction serialization and full synchronous WAL provide local
atomic append; incremental projection replay validates causal references,
roles and immutable identities. Retrying the same semantic event ignores
timestamp, producing the same original event ID without another row. The
separate manifest only authorizes roles; all actor names and references are in
the wire. Canonical bytes include every successful hypothesis, offer, receipt,
adoption/rejection, and verdict. DB overhead, role manifest, artifact bytes,
and invalid attempts are not network traffic measurements. Density counts only
independently passed, unique adopted changes, excluding rejected/failed/pending
changes. Receipt is not comprehension. Local timestamps are not network
latency. No authentication, external attestation or remote agent behavior is
claimed. Evidence refs and claims should contain short observable labels only.
