# Security Architecture & Hardening

## Threat Model & Controls

| Threat | Mitigation Implemented | Verification |
|---|---|---|
| Cross-Site WebSocket Hijacking (CSWSH) | `bridge.py` (`process_ws_request`) validates `Origin` header against `http://127.0.0.1:5173`, `http://localhost:5173`, `http://[::1]:5173` (or `ROYALE_ALLOWED_ORIGINS`), returning HTTP `403` for disallowed origins. | `test_process_ws_request_origin_enforcement` |
| Network exposure of local mic/device bridge | `bridge.py` and `server.cjs` bind exclusively to `127.0.0.1` by default. | Verified default `host="127.0.0.1"` |
| Malformed / oversized / flooding WebSocket frames | `validate_ws_message()` enforces UTF-8 decoding, `65,536` byte cap (`max_size`), JSON object structure, strict message-type allowlist, and `SlidingWindowRateLimiter` (40 msgs / 5s). | `test_ws_message_schema_validation`, `test_bridge_live_mode_rate_limit_and_error_paths` |
| Command injection / shell execution from speech | Speech transcripts are never passed to a shell or `eval`. `adb` invocations use `shutil.which("adb")` with list arguments and `shell=False`. | Static review + `test_controller.py` |
| Unauthorized real-device control | `AuthorizedADBBackend` refuses instantiation unless both `authorized=True` AND `ROYALE_ALLOW_ADB_EXECUTION=1` are explicitly set. Failure never falls back silently to `Simulator`. | `test_authorized_adb_backend_gating_and_no_silent_fallback` |
| Stale vision or duplicate accidental triggers | `ActionEngine` rejects stale snapshots (`max_snapshot_age_ms`), non-battle screens, and duplicate sequences within cooldown; `CommandDeduplicator` blocks duplicate voice triggers. | `test_duplicate_command_and_stale_snapshot_protection` |
| Ambiguous or negative speech causing unwanted moves | `parse_commands_detailed()` fails closed on negative words, uncertainty terms (`or`/`maybe`), conflicting directions, multiple cards in one clause, low Whisper confidence, or high `no_speech_prob`. | `test_voice_parser.py`, `test_voice_engine.py` |
| HTTP content injection / clickjacking / path traversal | `server.cjs` allows only `GET`/`HEAD`, restricts routes to `STATIC_FILES`, enforces `path.resolve` root containment, and sets `Content-Security-Policy` (`default-src 'self'`), `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, and `Referrer-Policy: no-referrer`. | `tests/server.test.cjs` |
| Log injection | `sanitize_log_text()` strips `\r`, `\n`, `\t`, and ASCII control characters before logging. | `test_origin_validation_rate_limit_and_log_sanitization` |
| Vulnerable dependencies | Pinned `requirements.txt` / `requirements-dev.txt` verified with `pip-audit` (`0` vulnerabilities after upgrading `pip` and `setuptools` in `.venv`). | `pip-audit` output |
