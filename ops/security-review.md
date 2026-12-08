# Independent review and regression fixes

This review used synthetic data and blocked sockets only. No OAuth, user token cache, real Keychain, or Microsoft account was used.

## Findings

1. MSAL's real cache-hit response omits id_token_claims and scope. The initial Auth.token assumed both existed. Fixed by binding the exact opaque token to the selected account/client/tenant/environment using MSAL's cache metadata and validating the full cached scope set. Real MSAL 1.39.0 with a synthetic TokenCache now exercises this behavior in tests/test_msal_cache.py, including wrong-account and unexpected-scope denials. No live OAuth or user credential cache was used.
2. Two apply calls could both observe prepared. The first could finish successfully while the delayed second finalized conflict over that success. Fix: claim prepared→awaiting_approval before fallible validation and require expected-state CAS for every finalization. Opening a new journal connection no longer rewrites active executing entries; prior() reports unfinished execution as outcome_unknown without replay.
3. A final upload PUT could return 201 with invalid JSON, which was misclassified as conflict. Fix: malformed/non-object/missing-ID successful upload responses are outcome_unknown and never restarted.

## Parent verification

`tests/test_review_regressions.py` first produced six expected failures on the unfixed implementation: stale apply erased verified state; a second journal connection rewrote active execution; invalid JSON, array JSON, empty body, and missing-ID body did not retain the required uncertain outcome.

After fixes, the six regressions passed. Together with test_integration.py, test_storage_failure.py and test_files_and_denials.py: 56 passed. The final independent parent run after the MSAL fix passed the complete suite, Ruff, strict mypy, manifest/endpoint checks, builds, wheel isolation and actual isolated Hermes doctor/validation entry functions. Commands, counts, outputs and rebuilt artifact hashes are in ops/offline-evidence.json. These are observed outputs, not planned checks.

## Deliberate gate

Actual isolated PluginContext→registry→clarify invocation still has no human callback. Production writes remain hard-disabled; do not replace this with a model-supplied approval flag or treat mocked confirmation as Desktop proof.
