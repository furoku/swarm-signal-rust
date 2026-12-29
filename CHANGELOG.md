# Changelog

## 1.1.1 — Resume audit and task handoff validation

- Antigravity (AGY, #2) contributed the read-only resume lineage and budget audit, synthetic fixture, tests and reference. Youray updated the optional preflight inventory and integrated the changes.
- Gemini Web (#1) contributed `tools/gemini-web/task_handoff_guard.py`, including the follow-up checks for malformed UTF-8, duplicate keys, non-finite numbers and invalid identifiers. Youray reviewed and applied the original guard revision and updated the manifest.
- Youray prepared the release metadata, localized documentation and archives. The native engine remains 0.1.0. The optional preflight reports `LOCAL_DIAGNOSIS_ONLY` and the guard reports `UNVERIFIED_AUXILIARY`.

## 1.1.0 — Rust-first public release

- Native Rust default user entry for offline demo, receipt/routing ledger, authentication, durable journal, scoped page/feed, local transport client/server, and file certificate issue/verify.
- No silent Python fallback. Existing agent workflow, analysis/plan/evaluation helpers and Python reference tests remain explicitly available.
- Linux x86_64 native package and source build; Apple Silicon macOS core and public launcher independently verified.
- Five-language README, technical guides and workflow/infographic SVGs.
- Native cache-local worker dispatch remains optional research mode, with default FIFO selection and all security checks unchanged.
- MIT license on owner-created material, third-party license notices and explicit measured limitations.

## Previous 1.0.0 product baseline

Established independent lane workflow, evidence-based additive evaluation without arbitrary ceiling, selective failure and receipt/correction tracking, independent completion certification, scoped local authenticated communication, durable journals, Python tools and optional native route projection. The earlier 1.5.9 line was the historical skill/runtime precursor; it is not the current Rust-first entry.
