# Homologation checklist — Milestone 5.3

Status: **basic functional homologation COMPLETE — H01…H08-B.3 approved on 2026-11-19.**
The system is ready for the versioning/publication preparation, but **not** for a 1.0 release:
the blockers in §7 remain open. Browser-level integration was evidenced on 2026-11-19.

Legend: [x] verified in this repository · [~] verified with a documented limitation ·
[ ] not verified / blocking.

## 0. Functional homologation result (H01…H08-B.3)

All items below were declared **APPROVED** by the product owner on 2026-11-19, following the manual
script below. The table separates the *manual* validation performed in the browser from the
*automated* evidence that backs each item, so the two are not conflated.

| Item | Official scope | Manual (browser) | Automated / API evidence |
|---|---|---|---|
| H01 | Interface and navigation (shell, sidebar, themes, i18n, pages render) | [x] approved | [x] Vitest app/a11y/contrast/i18n-parity/visual-regression suites |
| H02 | Conversation creation and persistence | [x] approved | [x] `POST/GET /api/v1/conversations` (201/200); conversation API + repository tests |
| H03 | Providers and models (status, catalog, default selection) | [x] approved | [x] `GET /api/v1/providers`, `GET /api/v1/models`, `GET|PUT /models/default`; API-page tests |
| H04 | Message sending and streaming integrity | [x] approved | [x] SSE `started` + 8 `content.delta` + one `completed`; `test_six_chunk_stream_persists_every_delta`; frontend H04 regression |
| H05 | Cancellation (stop button, composer recovery) | [x] approved | [x] `POST /cancel` 200 → `message.cancelled`; lock released; cancel/resend 409 window covered |
| H06 | Message history (pagination, reload, persistence) | [x] approved | [x] `before_sequence` pagination; history survives restart; reload-after-terminal tests |
| H07 | Switching between conversations (isolation, abort of the previous stream) | [x] approved | [x] `isolates conversations and aborts streaming when switching`; stream-abort + history reload tests |
| H08-A | Responsiveness (including 390 × 844) | [x] approved | [x] mobile drawer/focus-trap/Escape tests; ≤390 px topbar regression; 360/390/768/1024/1440 px validation |
| H08-B | Error handling and recovery | [x] approved | see B.1–B.3 below |
| H08-B.1 | Provider failure **before** any content (HTTP 500) | [x] approved | [x] `[[fail]]` → `message.failed`, `provider_unavailable`, `retryable=true`, empty content, lock released |
| H08-B.2 | Provider failure **mid-stream** (socket drop) | [x] approved | [x] `[[failmid]]` → `message.failed`, partial content `"Hello from"` preserved, lock released |
| H08-B.3 | Recovery: new message after a failure | [x] approved | [x] same conversation, history containing the marker → full 8-chunk `completed`; marker only read from the last user message |

H08-B simulation details (deterministic, reversible, homologation mock only):

- The homologation mock (a small standard-library NDJSON server kept outside the repository)
  recognises `[[fail]]` (immediate HTTP 500) and
  `[[failmid]]` (2 chunks, then abrupt socket close) **only in the last user message**, so a marker
  left in the history cannot affect later generations.
- No product code was changed to produce the failures; the provider error taxonomy and the engine
  terminal path already handled them.
- Reversal: stop sending the markers (no state persists), or restore the pre-change copy of the
  mock over the current script and restart mock + backend.
- Status on 2026-12-08 (post-publication audit): the markers were **not** reverted. The homologation
  backend (`127.0.0.1:18716`), the mock Ollama (`127.0.0.1:18726`) and the pre-existing dev backend
  (`127.0.0.1:18700`) are still running in loopback and respond `200`; Vite (5187/5173) is stopped.
  All three remain loopback-only and the product build is unaffected. Shutting them down or
  reverting the mock requires **specific authorisation**; until then they are left untouched.

What is **not** covered by this homologation: real inference quality (the mock is canned), live
OpenRouter credentials, multi-worker deployments, authentication, and the UI conversation
delete/rename affordances.

### Manual script (browser, approved 2026-11-19)

1. H01 — open the app, navigate the sidebar, switch theme and locale; pages render without errors.
2. H02 — create a conversation; confirm it appears in the sidebar and survives a reload.
3. H03 — check provider status and model catalog; select a default model and confirm it persists.
4. H04 — send a message; observe streaming deltas and the final complete text; composer re-enables.
5. H05 — start a generation and press Stop; the stream ends and the composer re-enables.
6. H06 — reopen the conversation; the full message history is present and paginates.
7. H07 — switch to another conversation mid-stream; the previous generation is aborted and the new
   conversation's history is isolated.
8. H08-A — repeat the main flow at 390 × 844; layout, drawer and composer remain usable.
9. H08-B — send `[[fail]]` (error before content), `[[failmid]]` (error mid-stream, partial preserved)
   and then a marker-free message in the same conversation (recovery works).

## 1. Backend API and persistence

- [x] `GET /health` and `GET /api/v1/health` return 200 with `checks.database = ok`
      (curl against a loopback uvicorn, temporary SQLite).
- [x] Create/list/get/delete conversations (201/200/204/404) with an error envelope that
      always carries `code`, `message` and `request_id`.
- [x] Send a non-streaming message: persisted as `completed` with provider/model, token
      counts and the full content returned by the provider.
- [x] Validation: blank content → 422 `validation_error`; unknown model → 400
      `model_not_found`; unknown conversation → 404 `conversation_not_found`.
- [x] Duplicate in-flight send → 409 `generation_in_progress`, no duplicate messages.
- [x] History survives a backend restart (same data dir, 12 messages replayed).
- [x] Interrupted generation (SIGKILL) is recovered on startup as `failed` /
      `interrupted`, partial content preserved, generation lock cleared.

## 2. Streaming, cancellation and resilience

- [x] SSE stream: `message.started` → N `content.delta` → exactly one terminal event
      (`completed`, `failed` or `cancelled`), verified over real HTTP/curl.
- [x] `POST /cancel` → terminal `message.cancelled` with `reason = cancelled`, partial
      content persisted, lock released.
- [x] Client disconnect over real TCP (socket reset mid-stream) → `cancelled` /
      `client_disconnect`, partial content persisted, lock released, no orphan task, no
      traceback in the server log.
- [x] Conversation deleted during generation → exactly one `message.failed` with
      `error.code = conversation_deleted`; deleted rows are not resurrected.
- [x] Server shutdown during generation: `shutdown()` barrier, bounded drain of
      generations/starts/finalisations, late starts rejected with 503
      `server_shutting_down`; clean uvicorn shutdown log.
- [x] Silent generation emits `: keep-alive` SSE comment frames (15 s interval) without
      affecting event order or the single-terminal invariant. Covered by engine, serialiser
      and parser tests; **not** re-observed over a live socket (test transport buffers).
- [x] Contention: `finalize_message` is a conditional update, `GenerationStream.close()` is
      idempotent, terminal writes are shielded from cancellation.

## 3. Web UI

- [x] 71 Vitest tests: streaming, cancellation, retry with `client_message_id`, conversation
      isolation/abort, history pagination, dropped deltas reconciled from the terminal
      payload, 409 without unsafe retry, 8 s cancel fallback, error localization for
      `conversation_deleted` and `server_shutting_down`.
- [x] `npm run lint`, `npm run typecheck` and `npm run build` clean on the installed
      toolchain (Node 18.19.1; CI pins Node 20).
- [x] SSE parser ignores comment frames (keep-alive) and caps unterminated frames at 1 MB.
- [x] **Browser → Vite → isolated backend end-to-end session** (Chromium 3572 headless via a raw
      CDP client, Vite `127.0.0.1:5186` proxying to `127.0.0.1:18715`, mock Ollama on `18725`):
      created a conversation from the UI, sent a message, rendered the streamed reply, cancelled a
      second generation ("Cancelada"), reloaded and recovered the persisted history. Evidence:
      `GET /api/v1/models/default 200`, `POST /api/v1/conversations 201`,
      `POST /messages 200` + SSE frames, `POST /cancel 200`; zero uncaught exceptions, zero HTTP
      5xx, only React Router v7 future-flag warnings and the expected `net::ERR_ABORTED` from
      intentional stream aborts.
- [~] Conversation deletion is API-only: the web client has no delete affordance, so DELETE was
      verified with `curl` (204, then 404) rather than from the UI. Feature gap, not a defect.

### H04 — content integrity with the mock provider

The mock's canonical reply is `Hello from the mock provider with slow chunks` (8 chunks). A
homologation run started the mock with `MOCK_CHUNKS=6`, so the wire (and therefore the persisted
row) legitimately ended at `...provider with`; the H04 expectation assumed the canonical 8-chunk
text. Pipeline integrity was verified end to end: mock emits 7 NDJSON lines → adapter yields 6
deltas → engine `parts` → persisted row → `message.completed.content`, all identical.
Regression tests: `test_six_chunk_stream_persists_every_delta` (backend) and
`finishes a short final chunk and re-enables the composer (H04)` (frontend). Start the mock without
`MOCK_CHUNKS` for the canonical text.

## 4. Security and repository hygiene

- [x] `.gitignore` covers `.env`, `.env.*` (except `.env.example`), `*.db`, `*.sqlite*`,
      `*.log`, `logs/`, `data/`, `.venv/`, `node_modules/`, `dist/`, `.coverage`,
      `htmlcov/`, `*.pem`, `*.key`.
- [x] No credential, token or key present in tracked or untracked-to-be-committed files
      (pattern scan over `docs/`, `orbit/`, `tests/`, `frontend/src`, `.env.example`).
- [x] `.env` is not tracked; `.env.example` contains only placeholders and comments.
- [x] Backend binds `127.0.0.1` by default, CORS list empty by default, no authentication
      layer (documented as loopback-only deployment).
- [x] `GET /api/v1/system/info` exposes platform/version only — no paths, env or secrets.
- [x] No build artefacts or databases staged; `git diff --cached` empty.
- [x] Preliminary security audit re-run on 2026-11-19 over tracked files plus the untracked-to-be-
      committed set: 0 matches for `sk-…`, `sk-or-v1-…`, `AKIA…`, `ghp_…`, private-key headers or
      `api_key=` assignments. `.env` is not tracked (`git check-ignore` confirms `.gitignore:16`).
      Only `.mypy_cache/3.12/cache.db` exists on disk outside the excluded trees — an ignored tool
      cache, not a database.
- [x] `LICENSE` is the canonical Apache-2.0 text and `SECURITY.md` exists (private reporting
      policy). Remote is `git@github.com:allandcnarciso/orbit-ai.git`; repo-local identity is
      `Allan Narciso <allandcnarciso@gmail.com>`.
- [x] Untracked-to-be-committed volume is 80 files / ~880 KB (frontend sources, new backend
      modules, tests, docs). `node_modules/`, `dist/`, `.venv/`, `*.db`, `*.log` and `.env` are
      excluded by `.gitignore` and were verified with `git check-ignore`.

## 5. Quality gates

- [x] `pytest -q` → 219 passed.
- [x] `ruff check .`, `ruff format --check .`, `mypy` → clean.
- [x] `npm test` → 71 passed; `npm run lint`, `npm run typecheck`, `npm run build` → clean.
- [x] Concurrency tests repeated: `test_chat_integrity + test_streaming_hardening +
      test_chat_api` → 70 passed three times consecutively.
- [x] Line coverage measured with a stdlib `sys.settrace` harness (no dependency install):
      `orbit/chat` 91.7–100 %, `orbit/conversations` 91.2–100 %, `orbit/providers`
      86.2–100 %, total **92.3 % (2222/2407 lines)** with 218/218 tests passing under
      instrumentation (measured at the 218-test baseline; the suite has since grown to 219).
      `orbit/providers/http.py` (86.2 %) and `orbit/chat/context.py` (94.4 %) are the weakest
      modules.
- [ ] `pytest-cov` installed and wired into CI with a floor (needs an approved install).

## 6. Commit and publication plan (NOT executed)

Ordered commits, each expected to be green in isolation:

1. `feat(providers): provider abstraction, HTTP retry client, model catalog`
   — `orbit/providers/*`, `orbit/api/routes/{models,providers}.py`, `orbit/api/schemas.py`,
   provider unit/integration tests, `.env.example`, `docs/{CONFIGURATION,INSTALL,RUNNING}.md`.
2. `feat(storage): conversations, messages, generations and migration 0002`
   — `orbit/storage/models.py`, `orbit/storage/migrations/versions/0002_*.py`,
   `orbit/conversations/*`, repository/service tests.
3. `feat(chat): generation engine, SSE contract and lifecycle hardening`
   — `orbit/chat/*`, `orbit/api/routes/conversations.py`, `orbit/api/serializers.py`,
   `tests/integration/test_chat_*.py`, `tests/integration/test_streaming_hardening.py`,
   `tests/fakes.py`.
4. `feat(web): React chat client with SSE, i18n and themes`
   — `frontend/**`.
5. `docs: architecture decisions ADR-017…ADR-021, status, changelog, homologation checklist`
   — `README.md`, `docs/ARCHITECTURE.md`, `ARCHITECTURE_DECISIONS.md`, `CHANGELOG.md`,
   `DEVELOPMENT_STATUS.md`, `TODO.md`, `docs/HOMOLOGATION.md`, `.github/workflows/ci.yml`.

Publication checklist (GitHub):

- [ ] Confirm `git log` author identity (repo-local `Allan Narciso <allandcnarciso@gmail.com>`).
- [ ] `git status` clean; no untracked secrets; `git diff --cached` reviewed file by file.
- [ ] `LICENSE` (Apache-2.0) and `SECURITY.md` present; prefer private vulnerability reporting.
- [ ] CI green on Node 20 + Python 3.12 with the same commands as §5.
- [ ] Tag `v0.1.0-dev` only after the browser integration item above is verified.
- [ ] Repository description/README do not claim features that are not in the tree.

## 7. Blocking gaps for a 1.0 release

1. Automated coverage gate (`pytest-cov` + floor) in CI; today coverage is measured manually with a
   stdlib tracer and is not enforced.
2. Credential management API and authentication — 1.0 must not ship with an unauthenticated
   API even on loopback (documented limitation today).
3. Multi-worker safety: generation registry and shutdown barrier are in-process; running
   more than one worker requires an external lock/queue.
4. Conversation management in the UI (create and read exist; delete/rename do not).
5. Remaining wall-clock `asyncio.sleep` pacing in race tests (13 occurrences) — acceptable
   today, but a load-sensitive CI risk.
6. Packaging/release automation (no `pyproject` console-script install story for the UI
   bundle, no container image, no versioned migration policy beyond auto-migrate).

## 8. Production deployment checklist (NOT executed)

Preparation only; every item needs explicit approval and a maintenance window.

**Host and network**

- [ ] Dedicated Unix user (no root), data dir `0700`, database `0600`, logs rotated.
- [ ] Bind `127.0.0.1` and expose only through a reverse proxy with TLS (Caddy/nginx); never `0.0.0.0`.
- [ ] Firewall: no inbound port except 443 (and 22 for administration); no public access to 18700/18716.
- [ ] `ORBIT_ENV=production`, `ORBIT_DOCS_ENABLED=false`, explicit `ORBIT_CORS_ORIGINS` if the UI is
      served from another origin.
- [ ] Secrets supplied by the service manager/environment, never in the repo or the SQLite file.

**Authentication (blocker for 1.0)**

- [ ] Authenticate the API (session or bearer token) before any non-loopback exposure; the proxy must
      not be the only control.
- [ ] Rate limiting and request-size limits at the proxy.

**Data**

- [ ] Back up `orbit.db` (WAL checkpoint + copy) on a schedule; test a restore.
- [ ] Document migration policy: `ORBIT_AUTO_MIGRATE=true` on start, with a pre-migration backup.
- [ ] Confirm startup recovery (`interrupted` messages, stale locks) after an unclean stop.

**Runtime**

- [ ] One worker only (in-process generation registry and shutdown barrier); a second worker needs a
      shared lock/queue.
- [ ] Health check on `/health` (database included) with restart-on-failure.
- [ ] Log aggregation and alerting on 5xx / `provider_unavailable` / `internal_error` rates.
- [ ] Resource limits: `ORBIT_REQUEST_TIMEOUT_SECONDS`, `ORBIT_GENERATION_TIMEOUT_SECONDS`,
      `ORBIT_MAX_OUTPUT_TOKENS` tuned to the host.

**Post-deploy verification**

- [ ] `GET /health` 200 with `checks.database = ok`.
- [ ] One streaming round-trip, one cancellation, one provider failure and one history reload.
- [ ] `/docs` reachable only from an authorised network (or disabled).
- [ ] Confirm no credentials or database files are reachable over HTTP.

## 9. CLI foundation homologation (M4-CLI.1, 2026-12-08)

Status: **H-CLI-01…H-CLI-05 approved** by the product owner. Scope: the native CLI foundation only
(no chat commands, auto-start, setup wizard or NDJSON streaming).

Validated manually in the project venv, with the `orbit` console script installed editable:

- `orbit --version` → `orbit 0.1.0.dev0`, exit 0; `orbit --help` → five global flags, exit 0; both
  work with **no backend** running and no provider configured.
- Loopback policy: external hosts, private ranges, credentials in the URL, non-http(s) schemes and
  paths/queries/fragments are rejected with exit 2 and empty stdout; literal `127.0.0.1`, `::1` and
  `localhost` (normalised to `127.0.0.1`) are accepted.
- Locales: pt-BR, en-US and es-ES render the same failure in the selected language.
- Output contract: `--json` writes exactly one `{ok, data|error{code,message,request_id}}` object to
  stdout with stderr empty; human mode writes diagnostics to stderr only; exit 2 on usage errors.
- SSE parser: fragmentation, CRLF/LF/CR, UTF-8 split across chunks, comments/keep-alive, multi-line
  `data:`, unknown events and the 1 MiB cap. A stream that ends **without** a terminal event leaves
  the incomplete frame discarded and fabricates no terminal event; classifying that as
  `stream_interrupted` is the consumer's job (M4-CLI.4).

Automated: 89 new CLI tests (unit + contract via `TestClient` + OpenAPI path coverage + AST
import guard); full suite 308 backend + 71 frontend; `ruff check`, `ruff format --check` and `mypy`
(54 files) clean; `pip check` clean with an unchanged 45-package venv.

Open items:

- Bare `orbit` exited 2 while `orbit --url …` exited 0 — **fixed in M4-CLI.2** (both exit 0).
- `orbit --help | head` exited 1 (BrokenPipeError) — **fixed in M4-CLI.2** (exit 0, silent).
- SSE EOF without a terminal event → `stream_interrupted` in the chat consumer (M4-CLI.4).
- Windows remains planned but **not homologated**.

## 10. CLI read-only commands homologation (M4-CLI.2, 2026-12-08)

Status: **H-CLI-06…H-CLI-15 concluded — 9 approved, H-CLI-07 approved with a reservation** (doctor
must make the CLI/server path distinction explicit; fixed in M4-CLI.2-FIX). Environment: isolated
loopback backend on `127.0.0.1:18742`, Ollama mock on `127.0.0.1:18743`, temporary SQLite under
`/tmp/orbit-cli2h`, no external provider calls.

Validated: `status` (human/JSON), `doctor` (CLI paths vs server), `providers` + `providers test`
(success, unconfigured, unknown), `models` (catalog, default marker), `--set-default` confirmed by
`GET /models/default`, backend offline (exit 3), client timeout (20 s, exit 3), provider timeout
(server 2 s, exit 4), empty catalog with provider errors (now exit 4 in human and JSON), credential
redaction with fictitious `sk-…`/Bearer/key/URL secrets (0 leaks), broken pipe (`PIPESTATUS` 0),
bare help and three locales.

Open items carried to M4-CLI.5: configurable client timeout and a dedicated “timed out” message;
translation of backend-provided messages; help formatting. `doctor` inspects the CLI process
environment, so its paths can differ from the server's — documented in the README CLI section.

Follow-up checks **H-CLI-16…H-CLI-18 approved** (2026-12-08): the provider discovery cache has a
**60 s TTL** (`MODEL_CACHE_TTL_SECONDS`); after expiry with the provider down, `orbit models` exits
**4** in human and JSON (`ok:false`), while a healthy backend returns the catalog and exits **0**.
Because only `orbit providers test <id>` invalidates the cache today, an explicit `--refresh` flag is
registered as a **future M4-CLI.5 proposal** (not implemented).

## 11. Managed backend homologation (M4-CLI.3.0, 2026-12-08)

Status: **M4-CLI.3.0-V2 approved** — 9/9 stages, 44 accumulated homologations (H-CLI-01…H-CLI-43,
including H-CLI-41-A and H-CLI-41-B). Scope: backend identity and the lifetime lock only. Discovery,
`orbit serve`, `server start/status/stop` and auto-start belong to M4-CLI.3.1 and are **not
implemented**. The temporary homologation servers were shut down.

### Real manual checks (executed against live loopback servers)

| ID | Subject | Result |
| --- | --- | --- |
| H-CLI-36…40 | instance identity and exposure, lock exclusivity, crash release, restart, directory and hardlink handling | approved (per the homologation record) |
| H-CLI-41-A | first part of the split check (server identity/lock surface) | approved |
| H-CLI-41-B | second part of the split check | approved |
| H-CLI-37 | `?timeout=nan` was **accepted** and started the server | **failed, fixed** — finite-number validation added; re-checked with `nan`, `inf`, `1e400`, negatives and duplicates → exit 78, no database or lock created; approved on re-run |
| H-CLI-42, H-CLI-43 | closing checks and final shutdown of the temporary servers | approved |

The detailed per-step observations for H36–H40, H41-A/B and H42–H43 live in the homologation session
record; this file records the approved outcome and the reproducible commands, not reconstructed
detail.

### Automated evidence (simulated, not platform homologation)

`pytest -q` → **433 passed** (351 before M4-CLI.3.0). Coverage includes canonical identity, UUIDv4
validation, SQLite parameter allowlist with finite `timeout`, local-filesystem rejection (filesystem
type injected), lock hardening, directory permissions, embedded-lifespan refusal of in-memory
databases, exit codes 75/78, and real-process concurrency (two/four processes, `kill -9`, distinct
`data_dir`s). These run on Linux ARM64 with temporary databases and injected/mock transports — they
are **automated evidence**, not a substitute for running the server on x86-64, WSL2, Windows or
macOS.

### Limits recorded (no unsupported claims)

Linux ARM64 is the homologated server platform. Linux x86-64 is *expected* to work but has **no
dedicated run**; WSL2 is pending; native Windows and macOS server support is future work. Overlay and
bind mounts are accepted but their locking semantics were not separately proven; network filesystems
are rejected only when `/proc/self/mountinfo` identifies them, and any unidentifiable filesystem is
refused as unverifiable. `create_app` embedded usage takes no lock and is outside the exclusivity
contract. In-memory SQLite is refused by the engine. Client CLI compatibility is tracked separately.

### Reproduce the H-CLI-37 fix

```bash
D=$(mktemp -d); chmod 700 "$D"
for T in nan inf 1e400 -1 '1&timeout=2'; do
  ORBIT_PORT=18790 ORBIT_DATA_DIR="$D" \
    ORBIT_DATABASE_URL="sqlite+aiosqlite:///$D/orbit.db?timeout=$T" \
    .venv/bin/python -m orbit; echo "$T -> $?"   # expect 78; no database or lock created
done

```
