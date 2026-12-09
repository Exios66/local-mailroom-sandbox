# Caveats — `rb1-r13b-devall-rc18-at-ff-i03`

- Archived generation (archive-20261201T203228Z-45cb49ef): superseded by a forced re-lock of the same run_id.
- Run state is `prepared`, not `done`: results are partial.
- No served-provider ledger rows for this generation (no served.jsonl in the run store, and SANDBOX_SERVED_LOG unset or not found).
- No experiment-log record matches this generation: headline scores are not recorded (never recomputed here).
- no items.jsonl rows
- docs/ config is the committed config today; the spec lock in logs/ is authoritative.
