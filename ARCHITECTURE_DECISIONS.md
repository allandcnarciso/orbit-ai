# Architecture Decisions

Significant, hard-to-reverse decisions only. Each entry: context, decision, alternatives,
consequences. New decisions append; superseded ones are marked, never deleted.

---

## ADR-001 — Modular monolith for the MVP

**Context.** One small team, a 4-core ARM64 VPS, and a 14-week horizon to a usable alpha.
The product surface (API, web UI, CLI, providers, tools, memory) is broad but the runtime is
a single process per user installation.

**Decision.** Ship a modular monolith: one Python package (`orbit`) with explicit module
boundaries (`core`, `storage`, `api`, `providers`, `agents`, `tools`, `memory`, `skills`,
`security`, `i18n`). Modules communicate through typed interfaces and dependency injection,
not through each other's internals.

**Alternatives.** Microservices (rejected: operational cost, no demonstrated need); a single
flat module (rejected: untestable, no boundary enforcement).

**Consequences.** Simple deployment and debugging; module boundaries must be policed by review
and tests. Splitting a module into a service later stays possible because the API layer only
depends on interfaces.

---

## ADR-002 — Independent agent runtime (no Hermes dependency)

**Context.** Hermes Agent is the development assistant used to build ORBIT AI. The product must
not inherit that dependency.

**Decision.** ORBIT AI owns its agent lifecycle, execution loop, planning, tool invocation,
permission checks, memory and provider abstraction. No runtime import of Hermes, no Hermes
configuration files, no reliance on its skill format at runtime.

**Consequences.** More code to write, but the product can outlive any single coding assistant.
Hermes-specific workflows stay in `AGENTS.md` and are never shipped in the wheel.

---

## ADR-003 — FastAPI application factory + lifespan

**Context.** The web server, CLI and tests must share configuration, database and startup
behaviour.

**Decision.** `orbit.api.app:create_app(settings)` builds the app; an `asynccontextmanager`
lifespan creates the engine, applies migrations, records startup state and disposes the engine
on shutdown. The CLI and tests call the same factory.

**Alternatives.** Module-level `app = FastAPI()` (rejected: implicit global config, hard to test
with isolated temp directories); dependency-injection frameworks (rejected: unnecessary weight).

**Consequences.** Two apps with different settings can coexist in one process (used by tests).
State lives on `app.state`, accessed through `orbit.api.deps`.

---

## ADR-004 — Async SQLAlchemy 2.0 + aiosqlite + Alembic

**Context.** Agent execution is I/O-bound (model streaming, tool HTTP calls). SQLite is the MVP
database; schema will evolve quickly.

**Decision.** Async engine (`sqlite+aiosqlite`), `async_sessionmaker`, declarative models with
`Mapped[...]`, Alembic as the single schema authority (including in tests and at startup).
`PRAGMA foreign_keys=ON`, WAL and a busy timeout are applied on connect.

**Alternatives.** Sync SQLAlchemy in a threadpool (rejected: awkward inside async agent loops);
`create_all()` without migrations (rejected: no upgrade path for installed users); PostgreSQL
(rejected for MVP: external service, install friction).

**Consequences.** SQLite writes remain serialised; long transactions must be avoided. The
database file is created with mode `0600` inside a `0700` directory because it will hold
credentials and conversation history. Alembic must be able to locate
`orbit/storage/migrations` in packaged builds (packaging milestone).

---

## ADR-005 — Auto-migrate on startup (desktop semantics)

**Context.** ORBIT AI installs as a local application, not a fleet of servers. Users will not run
migration commands manually.

**Decision.** Run `alembic upgrade head` during lifespan startup (`ORBIT_AUTO_MIGRATE=true`),
in a worker thread. A failure aborts startup rather than serving on a stale schema.

**Consequences.** One process per data directory is assumed for the MVP. Multi-worker deployments
would need an external migration step; not a supported configuration yet.

---

## ADR-006 — Pure ASGI request middleware

**Context.** Chat streaming will use Server-Sent Events. `BaseHTTPMiddleware` buffers and has
historically interfered with streaming and context variables.

**Decision.** Implement request-id/timing/access-log middleware as a raw ASGI callable that
wraps `send`, avoids buffering, and uses a `ContextVar` for correlation.

**Consequences.** Slightly more code; streaming responses stay unbuffered and errors are still
correlated. Access logging happens once per request.

---

## ADR-007 — Stable JSON error envelope

**Context.** CLI, web UI and third-party clients all consume the API; FastAPI's default error
shapes differ between validation errors and HTTP errors.

**Decision.** All errors return `{"error": {"code", "message", "request_id", "details?"}}`.
Unhandled exceptions return a fixed `internal_error` message; details go to logs only.

**Consequences.** Clients get one shape to parse. Documentation must list error codes per route;
internal messages are never leaked, which also limits debuggability from the client side.

---

## ADR-008 — Settings via pydantic-settings, secrets as `SecretStr`

**Context.** Configuration must work identically for the web server, CLI, tests and future
packaging; credentials must never be logged.

**Decision.** `Settings(BaseSettings)` with `ORBIT_` prefix and optional `.env`; credentials are
`SecretStr`; logging runs every formatted line through a redaction filter; `data_dir`/`log_dir`
resolve to platform-appropriate defaults with `/var/lib/orbit-ai` and `/var/log/orbit-ai` when
writable.

**Alternatives.** Dynaconf (extra dependency, less typed); bespoke env parsing (error-prone).

**Consequences.** `.env` is a development convenience only. Keyring-backed storage arrives with
the provider manager; until then credentials live in env or `.env` with `0600` permissions.

---

## ADR-009 — `system_state` key/value table for lifecycle state

**Context.** The setup wizard, first-run detection and last-start timestamp need durable state
before domain tables exist.

**Decision.** A small `system_state(key, value, updated_at)` table, accessed through a typed
`SystemStateStore`, created by migration `0001_system_state`.

**Consequences.** Domain-specific settings should graduate to typed tables rather than accreting
as opaque keys; the table stays limited to cross-cutting lifecycle flags.

---

## ADR-010 — Repository layout and documentation discipline

**Context.** Multiple agents and humans will contribute; the prompt defines a target tree.

**Decision.** `orbit/` (product code), `tests/{unit,integration,security}`, `docs/`, `installer/`
and `packaging/` later. Every module carries a docstring stating its responsibility; empty
placeholder packages are forbidden. Decisions, status and backlog are maintained in
`ARCHITECTURE_DECISIONS.md`, `DEVELOPMENT_STATUS.md` and `TODO.md`.

**Consequences.** Structure changes require an ADR and a doc update in the same change set.

---

## ADR-011 — Loopback-only development, no auth in the MVP

**Context.** The development VPS is shared with unrelated services.

**Decision.** Bind to `127.0.0.1:18700` by default; no CORS unless configured; never expose the
development API publicly. Authentication is out of scope until remote/multi-user use is designed.

**Consequences.** Acceptable for a local desktop-style MVP. Any remote exposure requires TLS,
authentication and a threat-model review first.

---

## ADR-012 — Provider abstraction with normalized errors

**Context.** ORBIT AI must support cloud and local inference without vendor logic leaking into the
agent runtime, and without exposing vendor payloads or credentials to clients.

**Decision.** `orbit/providers/base.py` defines vendor-neutral data types (`ChatMessage`,
`CompletionRequest`, `CompletionChunk`, `ModelInfo`, `TokenUsage`) and a `ModelProvider` protocol
(`list_models`, `complete`, `stream`, `test_connection`, `configured`, `aclose`). Adapters
(OpenRouter, Ollama) translate payloads and raise a normalized `ProviderError` taxonomy with a
stable API code and HTTP status. Retries are bounded (429/5xx, exponential backoff), streams are
parsed as SSE (OpenRouter) or NDJSON (Ollama), and upstream error text is redacted/truncated
before it reaches clients or logs.

**Alternatives.** A single generic OpenAI-compatible adapter (rejected: Ollama and future
providers differ in discovery/stream formats); per-vendor logic inside the runtime (rejected:
untestable, couples the core to vendors).

**Consequences.** New providers are additive (implement the protocol, register in
`build_registry`). Streaming retries are not automatic once tokens have been emitted. The
default model is persisted in `system_state` and is not yet validated against live discovery.

---

## ADR-013 — Conversation/message schema, ordering and idempotency

**Context.** Chat needs durable conversations, strictly ordered messages, resumable
generations and protection against duplicate submissions from retries.

**Decision.** `conversations` and `messages` are additive tables (migration
`0002_conversations_messages`). Primary keys are UUID4 hex strings. Message order is an explicit
per-conversation `sequence` with `UNIQUE (conversation_id, sequence)`; allocation is
MAX+1 inside a savepoint with up to three retries on `IntegrityError`. Roles and statuses are
constrained by CHECK clauses; `status` covers `pending|streaming|completed|failed|cancelled`.
Deletes cascade from conversation to messages via `ON DELETE CASCADE` (SQLite `foreign_keys=ON`
is already enforced per connection). Client retries are made idempotent by an optional
`client_message_id`, unique per conversation through a partial index; replaying the same content
returns the existing pair, reusing it with different content returns 409 `idempotency_conflict`.

**Alternatives.** Integer autoincrement message ids (rejected: leaks volume, awkward for future
sync); ordering by `created_at` (rejected: timestamp ties are common); soft-deleted conversations
(rejected for M3: archive status covers the use case, DELETE must remove data).

**Consequences.** Sequence allocation needs a retry path; callers must keep transactions short.
Batch mode in Alembic keeps future SQLite schema changes possible. Timestamps are stored as
`DateTime(timezone=True)` but SQLite returns naive values; serialization must attach UTC.

---

## ADR-014 — Generation lock, atomic turn creation and startup recovery

**Context.** A conversation must never run two generations concurrently, message creation and
locking must be atomic, and a crash or restart must not leave messages stuck in
`pending`/`streaming` or locks permanently held. SQLite allows a single writer and WAL readers
can fail with `SQLITE_BUSY_SNAPSHOT` if a read snapshot is upgraded to a write.

**Decision.** `conversations.active_generation_id` acts as a per-conversation lock. A turn is
created by a single transaction that (1) performs the lock `UPDATE ... WHERE active_generation_id
IS NULL AND status='active'` **before any read**, (2) inserts the user message (`completed`) and
the assistant placeholder (`pending`), and (3) updates conversation timestamps. A second request
sees `rowcount == 0` and receives `409 generation_in_progress` (or `conversation_archived`).
Repositories never commit; callers own the transaction boundary so no transaction is held during
provider calls or streaming. At startup, before serving traffic, `recover_interrupted()` marks
`pending`/`streaming` messages as `failed` with `error_code='interrupted'`, preserves partial
content, and clears every lock.

**Alternatives.** In-memory-only locks (rejected: lost on restart, invisible to recovery);
`SELECT ... FOR UPDATE` (unsupported by SQLite); optimistic version columns (rejected: more
moving parts without extra benefit single-writer).

**Consequences.** The lock is process-agnostic in the database but cancellation orchestration
(Phase 5) is in-process for the MVP. Recovery intentionally converts interrupted generations
into failures rather than resuming them. Multi-worker deployments will need a task registry
outside process memory.

---

## ADR-015 — Conversation REST contract, layering and UTC serialization

**Context.** The chat foundation needs a stable HTTP contract before the engine and SSE exist,
without leaking SQLAlchemy entities or provider logic into routes.

**Decision.** Routes under `/api/v1/conversations` are thin: they validate with Pydantic, call
`ConversationService`, and map entities through `orbit/api/serializers.py`. List endpoints use
explicit pagination envelopes (`items/total/limit/offset`; message history uses
`items/has_more/next_before_sequence` with a `before_sequence` cursor). Ordering is deterministic
(`updated_at DESC, id DESC` for conversations; `sequence` for messages). Status transitions are
limited to `active → archived`; archived conversations cannot be reactivated and DELETE is
physical with cascade. Timestamps are validated into an `UtcDatetime` annotated type that
attaches UTC to SQLite's naive values and serializes as `...Z`, so every API timestamp is
timezone-aware. Startup runs `recover_interrupted()` after migrations and before serving, and
the operation is idempotent.

**Alternatives.** Returning ORM models directly (rejected: leaks schema, invites lazy-loading
bugs); offset pagination for messages (rejected: message volumes grow monotonically, cursors are
stable); allowing archived → active (rejected: archive is terminal for M3).

**Consequences.** Clients must follow `next_before_sequence` for history. `PATCH` with
`provider: null` clears the stored selection. Message creation is intentionally absent until
Phase 4, so archived-conversation rejection is enforced in the repository rather than exposed as
an endpoint yet.

---

## ADR-016 — Deterministic concurrent idempotency

**Context.** Two simultaneous requests with the same `client_message_id` could both pass a
pre-lock idempotency lookup, then collide on the partial unique index and surface a raw
`IntegrityError`. Reading before writing also risks `SQLITE_BUSY_SNAPSHOT` in WAL mode.

**Decision.** `start_turn` acquires the generation lock with a single UPDATE before any read, then
resolves the idempotency key strictly under that write lock: a matching message with identical
content replays the turn and releases the lock acquired by this transaction; different content
raises `IdempotencyConflict`; no match proceeds to insert both messages. The user insert remains
wrapped in a savepoint, so a lost uniqueness race (e.g. an external writer) is rolled back to the
savepoint, the lock is released, the key is re-read, and either a replay is returned or the error
is re-raised. No process-global lock is introduced, so unrelated conversations proceed in
parallel.

**Alternatives.** In-process per-key `asyncio.Lock` (rejected: not durable across workers,
unnecessary for the single-writer MVP); catch-and-retry around the whole turn (rejected: hides
real errors and complicates the caller's transaction).

**Consequences.** Replay requests do acquire (and immediately release) the conversation lock, and
must commit to persist the release. Multi-process deployments still need a shared lock/task
registry; the database-level unique constraints remain the final safety net.

---

## ADR-017 — Conversation engine: resolution, budgeting, SSE and cancellation

**Context.** The engine must connect the REST/persistence layers to the provider adapters while
keeping transactions out of network calls, guaranteeing one terminal outcome, and supporting
cancellation and disconnects without weakening the generation lock.

**Decision.** `orbit/chat` contains a `ConversationEngine`, a `ModelResolver`, a deterministic
context builder and SSE event types. Resolution order is request → conversation → persisted
default; the selected model is validated against provider discovery cached for 60 seconds per
provider. Context uses a conservative `ceil(chars/4)` estimate, reserves output tokens (requested
or 1024, capped at 25% of the window), trims oldest messages first, and rejects a latest user
message that cannot fit (`context_too_large`). The atomic turn (lock + user message + assistant
placeholder) is committed before any provider call; context and finalization use separate short
sessions. Non-streaming replies use `provider.complete()`; SSE uses `provider.stream()` with a
background producer task feeding an `asyncio.Queue`, so cancellation can abort the provider call
and still persist a terminal `cancelled` outcome. Producer startup is synchronized with an
`asyncio.Event`, ensuring cleanup runs even if a client disconnects immediately. Events carry no
`id:` field; resume is explicitly unsupported. Cancellation and disconnects persist partial
content with reasons `cancelled` / `client_disconnect`; every terminal path releases the lock and
unregisters the generation.

**Alternatives.** Running generation inside the request task (rejected: cancellation races and
cleanup skipped when a task is cancelled before first execution); holding one database
transaction for the whole generation (rejected: SQLite write lock starvation); trusting
configured providers without discovery (rejected by the approved Phase 2 decision).

**Consequences.** Generation state lives in memory for cancellation; multi-worker deployments
need a shared registry. Partial content is flushed at most once per second during streaming;
clients must not assume token-level durability.

---

## ADR-018 — Terminal-state machine, shutdown and streaming resource bounds

**Context.** Phase 5 review found that cancellation could race with completion: a task cancellation
delivered during final persistence could overwrite a committed `completed` message with
`cancelled`, and an SSE client could receive a terminal event that disagreed with the database.
Immediate disconnects could also cancel a producer before its cleanup block ran, and shutdown did
not stop active generations before closing the database.

**Decision.** Terminal transitions are conditional writes
(`UPDATE ... WHERE status IN ('pending','streaming')`). The update returns the row; if another
terminal already won the race, the engine emits the event that matches the persisted status
instead of fabricating a second outcome. Generation producers handshake with an `asyncio.Event`
before `start_stream` returns, guaranteeing that cancellation/disconnect always reaches the
`try/finally` cleanup. The SSE queue is bounded (128 events) so a slow consumer applies
backpressure instead of unbounded memory growth; terminal events are delivered with a short
timeout and a sentinel. Each generation is capped by
`ORBIT_GENERATION_TIMEOUT_SECONDS` (default 300 s). Application shutdown calls
`engine.shutdown()`, which cancels all active handles with reason `server_shutdown`, waits for
their terminal persistence, and only then closes providers and the database.

**Alternatives.** Treating the last write as authoritative (rejected: completed replies could be
turned into cancellations); unbounded queue (rejected: memory growth under slow clients);
cancelling at shutdown without waiting (rejected: lock and status could remain non-terminal).

**Consequences.** Cancellation is idempotent while a generation is registered and reports
"nothing active" afterwards. Partial content is preserved on cancellation, failure and shutdown.
Multi-process deployments still need a shared registry; a crash mid-stream remains recoverable
only through startup recovery (`interrupted`).

---

## ADR-019 — Deletion during generation and the start barrier on process exit

**Context.** The Phase 3 audit found two lifecycle races. (A1) `DELETE /conversations/{id}`
cascades to messages, so a generation finalizing afterwards found no assistant row and raised
`ConversationNotFound` from inside its `CancelledError`/`ProviderError` handlers; the exception
escaped the producer task, `GenerationStream.close()` only suppressed `CancelledError`, and the
SSE response ended without a terminal event. (A2) `engine.shutdown()` swept the generation registry
without coordinating with the `_start_lock` handshake in `start_stream`, and model resolution ran
outside that lock, so a start could register after the sweep and keep calling a provider that the
lifespan was closing.

**Decision.** Finalization is idempotent against deletion: `_finish()` returns `None` when the row
is gone, every streaming branch converts that into a single `message.failed` event with
`error.code = "conversation_deleted"`, and nothing is persisted for a deleted conversation (the
persisted resource is authoritative; follow-up reads return 404). Non-streaming generation maps the
same condition to `404 conversation_not_found`. Process exit is a two-phase barrier: `_shutting_down`
is set before the registry is touched, `_start_lock` is held across `cancel_all` and the bounded
wait, and every start is tracked from entry until its turn is persisted (`_in_flight_starts`). A
start that observes the barrier before persisting raises `ServerShuttingDown` (`503
server_shutting_down`) instead of creating a turn. Waits use `asyncio.wait` rather than
`wait_for(gather(...))` so a task that ignores cancellation cannot stall exit.

**Alternatives.** Treating a missing row as an internal error (rejected: it is a legitimate client
action and must not produce a 500 or a dangling stream); emitting no terminal event for deleted
conversations (rejected: every stream must end deterministically, and silent closes are
indistinguishable from transport failures); holding the start lock across model resolution
(rejected: it would serialise discovery for unrelated conversations); leaving the exit wait
unbounded (rejected: providers may ignore cancellation).

**Consequences.** `conversation_deleted` is a new terminal SSE code and `server_shutting_down` a
new 503 envelope; both only occur at the edges of the lifecycle. The contract "exactly one terminal
event per stream" now holds even when the conversation disappears, and exit ordering is
deterministic: barrier → sweep → wait for generations → wait for in-flight starts → close providers.
A generation that outlives `timeout_seconds` is logged and left to finish; it will fail against the
closed provider, which is recorded as a failure rather than a cancellation.

---

## ADR-020 — Cancellation-safe terminal writes, idempotent stream close and authoritative content

**Context.** Milestone 5.3-B exercised the transport-level disconnect path (ASGI `http.disconnect`
with Starlette 1.10 / anyio, `asgi.spec_version` 2.3 as advertised by the installed uvicorn) and
found that the terminal write could be aborted mid-transaction: the producer was cancelled once by
`GenerationStream.close()` and again by the request's cancellation scope, so `_finish` (an inline
`await` inside the `CancelledError` handler) raised a second `CancelledError` before committing.
The assistant row stayed `pending`, the generation lock was never released and no terminal state was
recorded. The audit had also left partial persistence, the non-streaming engine timeout, streaming
`context_too_large`, replay of non-completed turns and the idempotency conflict at the API surface
without coverage.

**Decision.**
1. *Shielded terminal writes.* `ConversationEngine._finish` schedules `_persist_terminal` in its own
   task and awaits it with `asyncio.shield`. Cancellation of the producer can no longer abort the
   conditional UPDATE or the lock release; the caller still observes `CancelledError`.
2. *Tracked and drained finalisations.* Every shielded task is registered in `_finalizations` (removed
   on completion) and `engine.shutdown()` drains the set with a bounded `asyncio.wait`, so durable
   terminal state still precedes provider/database teardown.
3. *Idempotent close.* `GenerationStream.close()` cancels the producer at most once. A second call
   (the SSE serialiser and the nested async-generator finaliser both reach it) is a no-op instead of
   interrupting an in-flight finalisation.
4. *Deterministic disconnect plumbing.* `_sse_events` closes the stream in a `finally`, so the
   route-level cancellation from `http.disconnect` cancels and awaits the producer instead of
   depending on garbage collection of a suspended async generator.
5. *Authoritative content.* Deltas remain advisory under backpressure; `message.completed.content`
   and `message.cancelled.content` (and the persisted row) are the full reply. The web UI replaces
   its accumulated text with the terminal payload before reloading history.
6. *Eventually consistent cancellation.* `POST /cancel` only requests cancellation. The terminal
   write happens asynchronously, so the row may still be open immediately afterwards and a resend in
   that window receives `409 generation_in_progress`. This is documented behaviour, not an error.
7. *Replay attribution.* `_terminal_event` reports `message.provider`/`message.model`, so a replay
   describes the turn that was persisted rather than the conversation's current selection.

**Alternatives.** Awaiting `_finish` inline and retrying on cancellation (rejected: a retry loop
cannot distinguish repeated cancellation from a slow provider and risks a busy loop); backgrounding
the finalisation without tracking (rejected: shutdown could close the database under a pending
write); fire-and-forget terminal writes on disconnect (rejected: it breaks the "one durable terminal
state" guarantee and can leave the lock held); waiting for the write inside `POST /cancel` (rejected:
it would make cancellation latency provider-bound and could block the event loop).

**Consequences.** Terminal persistence is decoupled from the producer's cancellation state at the
cost of one short-lived task per terminal outcome. On a disconnect the client may never see a
terminal event (it is gone) while the row still transitions to `cancelled`/`client_disconnect`. The
ASGI harness covers application-level disconnects, not raw TCP loss: the same code path is exercised
(Starlette cancels the response generator), but socket-level behaviour remains unverified in tests.

---

## ADR-021 — SSE keep-alive comments, error localization and coverage tooling

**Context.** Milestone 5.3-C1 validated the HTTP/SSE surface over loopback and found no heartbeat:
a generation whose provider stayed silent (reasoning models, slow first token, proxies with idle
timeouts) could be closed by an intermediary even though the backend was healthy. The audit also
flagged that `conversation_deleted` and `server_shutting_down` — both introduced after the initial
web UI — had no translations, so the chat bubble fell back to a generic message or the server's
English text. Finally, coverage is still unquantified because `pytest-cov`/`coverage` are not
installed in the pinned environment, and installing them was out of scope.

**Decision.**
1. *Keep-alive as SSE comments.* `GenerationStream.__aiter__` waits on the queue with
   `asyncio.wait_for(..., SSE_HEARTBEAT_INTERVAL_SECONDS)` (default 15 s) and yields a `Heartbeat`
   event on timeout. `Heartbeat.to_sse()` renders `: keep-alive\n\n`. Cancelling `Queue.get()` is
   safe: a delivered item stays queued, so no event is lost. Comment frames are not domain events,
   are not persisted, and do not affect the "exactly one terminal event" invariant.
2. *Localized new error codes.* `errors.conversationDeleted` and `errors.serverShuttingDown` were
   added to pt-BR/en-US/es-ES (parity test enforces equality) and mapped in
   `describeError.codeKeys`. `localizedErrorForCode` lets the SSE handler prefer the local string and
   fall back to the server text only for unknown codes. HTTP status/retry semantics are unchanged.
3. *Coverage.* stdlib `trace --count --summary` is used as a stop-gap. It produced 100 % line
   coverage for 21 modules but did not instrument `orbit/chat/engine.py`, so the most important
   module remains unmeasured. `pytest-cov` (+ a coverage floor for `orbit/chat`,
   `orbit/conversations`, `orbit/providers`) remains a P1 TODO requiring an approved dependency
   install.

**Alternatives.** WebSocket pings (rejected: the contract is HTTP+SSE and resumes are out of scope);
`event: heartbeat` frames (rejected: clients would need to special-case a new event; comments are
stock SSE and parsers already ignore them); heartbeat inside the route generator with
`wait_for(anext(...))` (rejected: cancelling `anext` closes the stream and would abort generation);
blocking `POST /cancel` until finalization (rejected in 5.3-B); adding `uuid`/`expires` headers
(rejected: no contract benefit).

**Consequences.** Idle streams stay open behind proxies and the wire carries one comment line per
15 s of silence. Because the interval is a module constant, tests patch it to milliseconds; the
default stays conservative to avoid needless traffic. httpx's ASGITransport buffers whole bodies,
so mid-stream keep-alive cannot be observed through it — the serialiser and the stream are tested
directly, and real uvicorn behaviour was observed in 5.3-C1 with curl. Browser-level UI validation
against the Vite dev server is still pending because the process start is blocked by the approval
layer; this must not be reported as validated until it actually runs.

**Update (2026-12-08).** The pending browser validation was subsequently evidenced: Milestone 5.3-C3
ran a headless Chromium → Vite → isolated backend session over CDP (create, stream, cancel, reload),
and the functional homologation H01…H08-B.3 was approved by the product owner on 2026-11-19. The
paragraph above is preserved as the state at decision time; the keep-alive design itself is
unchanged.

---

## ADR-022 — Native CLI Architecture and Local Backend Lifecycle

**Status: ACCEPTED (2026-12-08).** Approved by the product owner; implementation has not started yet —
the CLI milestone (M4-CLI) is planned, not implemented.

**Context.** Product Milestone 4 still lacks its native CLI. The CLI must give the same capabilities
as the Web UI (providers, models, conversations, streaming chat) without becoming a second runtime:
the backend already owns every business rule, the generation lifecycle and the only writer of the
SQLite database (ADR-004, ADR-013…ADR-021). Two constraints collide if the CLI runs the app
in-process: (a) a second process would open the same SQLite file and compete for the single writer;
(b) the AGENTS.md rule says "no duplicated business logic between CLI and API; both use
`orbit.api.app.create_app`". Authentication does not exist yet (ADR-011), so any surface must stay on
loopback. A future Android/Desktop client will reuse the same HTTP contract, which makes the CLI the
first external consumer and a de-facto contract test.

**Decision.**

1. *Thin client, single authority.* The CLI is a Typer application whose commands are **HTTP/SSE
   clients** of the local API; Rich is used only for presentation. Business rules, persistence and
   the generation lifecycle stay in the backend. `orbit serve` is the **only** CLI command that calls
   `create_app`; every other command talks to a running server.
2. *No database access.* The CLI never opens the SQLite file, never runs Alembic, and never imports
   `orbit.storage`, `orbit.conversations`, `orbit.chat` or `orbit.api.routes`. It may import
   `orbit.core.config` (`Settings`), `orbit.__version__` and `orbit.api.schemas` (pydantic DTOs, which
   are a contract module, not business logic). An import-guard test enforces this boundary.
3. *Synchronous HTTP client behind an injectable transport.* Commands use `httpx.Client`
   (`follow_redirects=False`, `trust_env=False`). A small `HttpTransport` protocol wraps the client so
   tests can inject `MockTransport` or a Starlette `TestClient`; `httpx.ASGITransport` is **never**
   combined with the synchronous client (its interface is async-only). Streaming, disconnection and
   cancellation are tested against a **real uvicorn server on an ephemeral loopback port**.
4. *URL validation (security boundary).* Until authentication exists the CLI accepts only loopback:
   literal `127.0.0.1` and `::1`; `localhost` is normalised to `127.0.0.1` explicitly; any other
   hostname is rejected without resolution. URLs containing userinfo (`user:pass@`) are rejected, as
   are `http(s)` URLs with a non-loopback port mapping after normalisation. `--allow-remote` is not
   implemented, redirects and environment proxies stay disabled. Because only literal loopback
   addresses are accepted, there is no DNS answer to rebind and the peer check does not depend on
   private httpx internals; any additional transport-level verification (for example a future
   hostname path) is specified in M4-CLI.3.
5. *Server discovery and lifecycle.* A server is considered reusable when `/health` returns 200
   **and** `/api/v1/system/info` reports the expected application name **and a compatible API v1
   contract** (compatibility is defined by the API contract, independent of the product version).
   An instance record (`<data_dir>/server.json`) is **not** required: a backend started manually by
   the user is reusable once the handshake succeeds, and **reuse never implies ownership**. When no
   compatible server exists the CLI may start one (M4-CLI.3) under a per-data-directory lock
   (`server.lock`, `O_EXCL`, stale detection by PID **plus** process start time and executable
   identity), with a bounded startup timeout (15 s) and an instance record (`pid`, `start_time`,
   `executable`, `instance_id`, `data_dir`, `started_by_cli`). A second server for the same data
   directory is never started. The CLI never terminates a process whose ownership it cannot prove.
6. *Process identity.* PID alone is not proof: the record includes the process start time
   (`/proc/<pid>/stat` on Linux, `GetProcessTimes` on Windows) and the executable identity. A PID that
   was reused by another process is treated as a stale lock, not as ownership.
7. *SSE parsing.* Incremental UTF-8 decoder; accepts CRLF, LF and lone CR; ignores comment lines
   (`: keep-alive`); concatenates multiple `data:` fields with `\n`; ignores unknown event names;
   caps a single frame at 1 MiB; discards an incomplete trailing frame at EOF with a warning; treats
   EOF without a terminal event as `stream_interrupted`. Terminal events (`message.completed`,
   `message.failed`, `message.cancelled`) carry the authoritative content and reason.
8. *Output semantics.* TTY: Rich `Live` renders deltas and the final render is **replaced** by the
   authoritative content (no duplication). Non-TTY: output is **buffered** until the terminal event
   and then written once from the authoritative content — safe for pipes and logs. Conventional
   commands under `--json` emit **one object**: `{"ok": true, "data": …}` on success or
   `{"ok": false, "error": {"code", "message", "request_id"}}` on failure. Streaming commands emit
   **NDJSON**: one object per `delta`, then a **single authoritative terminal event** — the stream
   never repeats the final content in a second object. stdout never carries presentation text;
   diagnostics go to stderr. `--stream-raw` is **postponed** and out of scope for this milestone.
9. *Cancellation.* A synchronous client blocked in a socket read cannot issue `POST /cancel` on the
   same connection, so cancellation uses a **separate short-lived `httpx.Client` in a worker thread**
   (own timeout, no shared connection pool). First Ctrl+C (SIGINT handler in the main thread, portable
   across Linux and Windows): request cancellation, keep reading until the terminal event or a bounded
   wait (10 s). Second Ctrl+C: close the response (the backend persists `client_disconnect`), warn if
   no terminal was observed, and exit 130. The generation lock is owned and released by the backend;
   the CLI verifies the outcome with a follow-up `GET /conversations/{id}` and never edits the DB. If a
   cancellation races with a natural completion, the **persisted state prevails**: the CLI reports the
   terminal event that matches the persisted status (`completed` is not downgraded to `cancelled`) and
   never substitutes its own guess.
10. *Exit codes.* `0` success · `1` internal error · `2` usage/config · `3` backend unreachable or
    shutting down · `4` provider unavailable/timeout · `5` resource not found · `6` validation ·
    `130` user interruption. API `code` and `request_id` are preserved in human messages (stderr) and
    in the JSON error object.
11. *Internationalisation.* pt-BR, en-US and es-ES from the foundation, in typed catalogs that do not
    import Typer/Rich, with parametrised messages, key-parity tests and `--lang`/`ORBIT_LANG`/locale
    fallback. The catalogs **stay in `orbit/cli/i18n`** for this milestone (no shared `orbit/i18n`
    package now); being presentation-independent, they can be reused by another surface later
    without moving them first.
12. *Portability.* Linux ARM64/x64 first; Windows paths are designed but **not homologated**. Process
    identity, file locking (`fcntl` vs `msvcrt`), signal handling, console encoding and path handling
    sit behind small abstractions so the commands stay platform-neutral. No platform is claimed as
    supported before it is tested.

**Alternatives.** *In-process CLI* (import `create_app`, call services directly): rejected — two
writers on one SQLite file, duplicated lifecycle/registry semantics, and the Android client could not
reuse anything. *Async CLI* (`AsyncClient` + `ASGITransport` in tests): deferred — Typer and signal
handling are synchronous, and the async path adds complexity without a current requirement.
*TestClient for everything*: rejected — it buffers the body, so streaming and cancellation cannot be
observed. *Trusting `localhost`/DNS*: rejected — a hostname can resolve outside loopback.

**Justifications.** The HTTP boundary is the only place where Web UI, CLI and a future Android client
share one contract, and it keeps the single-writer SQLite invariant. Contract tests against
`/openapi.json` plus real-socket streaming tests give the same fidelity as the homologation already
performed for the Web UI.

**Consequences and trade-offs.** The CLI cannot work without a server (auto-start arrives in
M4-CLI.3), and it adds a client layer that must track the API contract; an OpenAPI contract test
mitigates drift. Cancellation needs one extra thread and connection per interrupt. Stopping a server
is restricted to instances proven to belong to the CLI (`started_by_cli` plus identity match); the
full lifecycle rules — ownership, stale-lock recovery and stop semantics — are reviewed in
M4-CLI.3. The CLI never gains direct database access, which is a feature, not a limitation.

**Security constraints.** Loopback-only URLs with literal IPs, `localhost` normalisation, peer-address
re-check, no redirects, no environment proxies, no credentials in URLs or logs (`SecretStr` and the
existing redaction), no `--allow-remote`. Nothing may be exposed beyond `127.0.0.1`/`::1` until
authentication exists (ADR-011).

**Testing strategy.** Unit: SSE parser (fragmentation, CRLF/LF, UTF-8 split across chunks, multiple
`data:` lines, comments, 1 MiB cap, incomplete frame, unknown event), exit-code mapping, URL
validation/normalisation, i18n key parity, output formatting with `MockTransport`. Contract:
TestClient against the real app for non-streaming endpoints, plus a test that every route/field the
CLI uses exists in `/openapi.json`. Integration: real uvicorn on an ephemeral port for streaming,
Ctrl+C cancellation, client disconnect and terminal timeout. Manual: a scripted homologation
mirroring H01–H08.

**Acceptance criteria.** `orbit --help`/`--version` work; only loopback URLs are accepted (tests for
`localhost`, `::1`, arbitrary host, credentials, redirect, env proxy); streaming shows deltas and the
authoritative content exactly once; first Ctrl+C yields a terminal `cancelled` and releases the
generation lock; exit codes follow §10; `--json` emits exactly one `{ok, data|error}` object for
conventional commands, while streaming emits NDJSON ending with a **single authoritative terminal
event** (never a repeated content object); i18n parity passes for three locales; no CLI module imports
storage/chat/routes.

**Known limitations.** No authentication; Windows not homologated; no process management or auto-start
yet (M4-CLI.3); cancellation relies on a helper thread; terminal Markdown rendering is plain text;
model pricing is not displayed (the API does not define units).

**Pending decisions.** The detailed NDJSON schema (field names and event payloads) must be specified
**before M4-CLI.4**; auto-start ownership, stale-lock recovery, stop semantics and any additional
transport-level peer verification are reviewed in M4-CLI.3; the cancellation bounded wait (10 s) is
validated in M4-CLI.4; Windows remains planned but not homologated.

---

## ADR-023 — CLI Backend Lifecycle: Instance Identity, Locks and Ownership

**Status: ACCEPTED (revision 3, 2026-12-08).** Complements ADR-022; nothing here is implemented yet.

**Context.** ADR-022 requires the CLI to discover, reuse and (optionally) start a local backend and to
stop only servers it provably owns. Revisions 1–2 mixed lock scopes, deleted lock files, used an
unavailable pidfd API, and left aliasing, legacy servers, record integrity and log secrecy
underspecified. Revision 3 closes those gaps and fixes the scope to what can actually be verified:
one local, file-backed SQLite database per server.

**Decision.**

1. *Instance identity.* Each server run has a UUIDv4 that is stable for the whole lifespan and
   exposed as an additive `instance_id` field on `/api/v1/system/info`. A CLI that starts a server
   generates the UUID itself and passes it through `ORBIT_INSTANCE_ID`; the server uses that value
   when it is a valid UUID and generates one otherwise. This makes ownership verifiable: the CLI only
   claims a server whose reported `instance_id` equals the UUID it generated. A server answering
   `/health` without `instance_id` is **legacy**: reusable, never managed, never stoppable.

2. *Database identity — path based, local, file-backed only.* The identity is the resolved path of the
   SQLite file (`Path(realpath(dirname)).joinpath(basename)` via `resolve(strict=False)`), so
   symlinks, `..`, relative paths and every equivalent `database_url` collapse to one value even
   before the file exists. The canonical value is the **full SHA-256 hex digest** of that path;
   abbreviated forms are a presentation concern only. Lifecycle ownership is restricted to a local
   file-backed SQLite database: `:memory:`, non-SQLite URLs and network filesystems are rejected for
   start/stop as unverifiable (a manually started server there remains reachable through the API but
   is outside this ADR's guarantees). The identity is exposed opaquely as
   `database_identity: "sha256:<64 hex>"` in `/system/info` — no paths, no credentials.

3. *Hardlinks are rejected, not supported.* When the database file exists with `st_nlink > 1`, every
   supported entry point refuses to start. Two hardlinked paths would otherwise produce two identities
   while sharing one file. A hardlink created while a server is running is a documented limitation.

4. *Lock location is derived from the identity.* For a file-backed database the two lock files live
   next to it — `<db_parent>/.orbit.<db_name>.server.lock` and `.orbit.<db_name>.control.lock` — with
   the parent created `0700` when missing. Two `data_dir`s or `database_url` spellings that reach the
   same file therefore contend on the same locks. `--url` never participates in locking.

5. *Two advisory locks, never deleted.*

   | Lock | Holder | Mode | Lifetime |
   | --- | --- | --- | --- |
   | `*.server.lock` | server process | exclusive, non-blocking | whole life, from before engine/migrations |
   | `*.control.lock` | CLI | exclusive, blocking within the startup budget | start orchestration **and** the entire stop sequence |

   The control lock is held for the full shutdown path — signalling, waiting and confirmation — and is
   released only when the stop is confirmed or the 10 s stop budget expires. Both locks use
   `fcntl.flock` on POSIX (`msvcrt.locking` on Windows). Lock files are **never unlinked**, not even
   when they look stale: removing a file another process holds open breaks mutual exclusion, and an
   advisory lock is already released by the OS when its holder dies.

6. *Acquisition order, single startup budget, no deadlock.* CLI: take `control` → probe handshake →
   spawn → child takes `server` → health and identity check → write record → release `control`. The
   server never takes `control`; the CLI never takes `server`, so there is no inversion. The startup
   budget is a **single 15 s window measured on a monotonic clock** covering lock acquisition, spawn,
   handshake and record write; exceeding it fails the start with exit 3.

7. *Ownership is proven, never assumed.* A server is recorded as `managed=true` only when **all** of
   the following hold: the child was spawned by this CLI in this invocation; the process identity
   captured right after `Popen` (pid, start time, executable) still matches the OS; the handshake
   reports `instance_id` equal to the UUID this CLI generated; and `database_identity` matches the
   local canonical value. If the port answers with a **different** `instance_id`, a concurrent server
   won the race: the CLI reuses it as an unmanaged server, never writes a managed record and never
   claims ownership.

8. *Stop proof, pidfd and the control lock.* `server stop` requires `managed=true`, matching process
   identity, matching database identity and a matching `instance_id` from the API. It holds
   `control` for the whole sequence, then on Linux opens `os.pidfd_open(pid)`, re-reads start time and
   executable and compares them with the pre-open values, and signals through
   `signal.pidfd_send_signal(pidfd, signal.SIGTERM)`. If pidfd is unavailable, or any verification
   fails, the stop is **refused** (exit 1) without signalling — there is no racy fallback. The CLI
   waits up to 10 s with `control` held and reports success or failure. **No automatic `SIGKILL`.**

9. *Cleanup of a failed child uses the same proof.* A child that does not become healthy may be
   terminated only after verifying pid, start time and executable through a pidfd opened for that
   child; without pidfd or with any mismatch the CLI reports the child and leaves it to the operator.
   No insecure fallback, no escalation.

10. *Entry points and `create_app`.* All supported entry points (`python -m orbit`, `orbit serve`,
    `orbit server start` and CLI auto-start, which converge on one bootstrap) acquire the lifetime
    lock before constructing the engine, running migrations or binding. `create_app` remains a pure
    factory: embedded usage (tests, ASGI transports) gets an `instance_id` but takes no lock and is
    explicitly outside the exclusivity contract; tests that need exclusivity use the bootstrap on an
    ephemeral port. A regression test asserts the lock precedes `create_engine`.

11. *Explicit URL, `serve` and non-starting commands.* `--url` only connects and disables auto-start.
    `orbit serve` records itself as `managed=false`. `doctor`, `server status` and `server stop` never
    start a backend. Other commands may start one unless `--no-start`. `--port 0` is not supported.

12. *Unknown port, stale records, timeouts.* A port occupied by a service failing the handshake is
    refused with exit 3; the occupant is never signalled and no random port is chosen. A record with a
    mismatched identity is preserved as `server.json.stale-<timestamp>` under `control`, never
    overwritten or deleted. Startup budget 15 s; stop budget 10 s.

13. *Records are structural and credential-free.* `server.json` is written from an explicit
    **allowlist** of typed fields (`schema`, `instance_id`, `pid`, `start_time`, `executable`, `argv`,
    `host`, `port`, `data_dir`, `database_identity`, `version`, `api_version`, `managed`,
    `started_at`, `log_path`); unknown fields are rejected on read. No credentials, tokens or
    environment dumps are ever stored. Redaction applies to free-text diagnostics and logs but **never**
    to ownership fields, whose values are validated by type and identity comparison instead of string
    substitution.

14. *File hardening.* Records, locks and logs are created `0600` inside `0700` directories. Lock files
    are opened with `O_NOFOLLOW` and must be regular files owned by the current user with mode `0600`
    and `st_nlink == 1`; a symlink, foreign owner, wrong mode or hardlinked lock causes a refusal.
    Lock files are never deleted.

15. *Legacy servers and platform scope.* Servers from binaries predating this ADR take no lifetime
    lock and report no `instance_id`: they are reusable through the API, never managed, never
    stoppable, and give **no exclusivity guarantee** — stated in the release notes, not hidden.
    Automatic migration of legacy servers is out of scope. Linux (x86_64/ARM64) is the homologated
    target; Windows is designed behind small abstractions but `server stop` needs pidfd and therefore
    refuses there in this milestone, so no support is claimed.

**Alternatives.** *Per-`data_dir` lock*: rejected — two data dirs can share one database.
*Inode-based identity*: rejected — unstable across restore/replace; hardlinks are detected separately.
*Deleting stale lock files*: rejected — breaks the advisory inode guarantee. *Single lock for start and
life*: rejected — start/stop would block on a live server. *pidfd fallback*: rejected — a racy stop is
worse than a refused one. *Automatic SIGKILL*: rejected. *Random free port*: rejected — hides
conflicts. *Hardlinks or network filesystems*: rejected as unverifiable in this version. *Assuming
ownership when any server answers on the port*: rejected — the instance UUID is the proof.

**Consequences and trade-offs.** The `/system/info` additions (`instance_id`, `database_identity`) are
additive but are backend edits needing their own approval and contract tests; `ORBIT_INSTANCE_ID` is an
additive environment input. Locks live next to the database, so read-only or network media cannot host
a managed server — acceptable because the server writes the WAL anyway. Stops are conservative: a hung
server requires an operator. Legacy servers keep working without protection, and Windows stops are
unsupported in this milestone.

**Security constraints.** Loopback-only URLs (ADR-022 §4); no proxy, no redirects. Signals only after
full identity verification, only through pidfd, with `control` held for the whole sequence. Lock and
record paths derive from the database identity, so they share the data directory's trust boundary
(`0700`, user-owned); lock files are additionally hardened against symlinks and foreign owners.
Records contain no secrets, and redaction never rewrites identity fields.

**Testing strategy.** Unit: identity normalisation (relative, `..`, symlink to file and parent,
`database_url` variants, non-file URL rejection), stability before/after creation, full SHA-256 value,
hardlink refusal, record allowlist and unknown-field rejection, atomic write and permissions, lock-file
hardening (symlink, mode, owner, `st_nlink`), identity comparison matrix, `run_server` locking before
`create_engine`, redaction limited to diagnostics. Concurrency with real processes: two `serve` on one
database → exactly one wins; two `server start` → one server and both CLIs see the same `instance_id`;
distinct `data_dir`s sharing one `database_url` → same locks; simultaneous first start on a
not-yet-created database; symlinked vs real path → shared lock; hardlinked database → refusal;
`kill -9` → lock released and next start works; concurrent start + stop → bounded, `control` held until
confirmation. Racing server: a foreign server answering on the port with a different `instance_id` →
reuse, no managed record. PID recycled: record with a live foreign PID and mismatched start time →
stop refuses. TCP: unknown service → refusal without touching it; legacy server → reusable but not
stoppable; server ignoring `SIGTERM` → 10 s timeout reported, no `SIGKILL`.

**Acceptance criteria.** Managed records only for servers whose `instance_id` matches the UUID this CLI
generated; one canonical identity for every alias except hardlinks (refused); lifetime lock acquired
before any SQLite open and migrations in every supported entry point; no lock file ever deleted and all
locks hardened; `control` held through the whole stop sequence; stop refuses on any mismatch or when
pidfd is unavailable; no `SIGKILL`; `--url` never spawns; `doctor`/`server status`/`server stop` never
spawn; unknown port refused; stale record preserved; single 15 s monotonic startup budget; 10 s stop
budget; records allowlisted and credential-free; files `0600` in `0700`; legacy servers reusable and
never managed; Linux concurrency tests green.

**Known limitations.** Hardlinks are unsupported (detected only when the file exists); network
filesystems and non-file databases are outside the guarantees; legacy servers provide no exclusivity;
`create_app` embedded usage is unprotected by design; records give no cryptographic proof; redaction is
best-effort for third-party output; logs are not rotated; `server stop` is unavailable on Windows;
`--port 0` is unsupported.

**Pending decisions.** Windows stop strategy (needs a pidfd equivalent); log rotation policy (CLI.5);
whether `--port 0` should exist; automatic migration of legacy servers.

---

**Update (2026-12-08) — implementation status and platform matrix (revision 4).** Every decision
above stands; this update records what is implemented, what was homologated and what is merely
planned.

- **Implemented:** UUIDv4 `instance_id` (honoured from the environment only when it is a valid v4
  UUID; `v1/v3/v5`, empty or invalid values are refused) and full SHA-256 `database_identity` over
  the canonical database path, exposed additively on `/api/v1/system/info`; exclusive persistent
  `server.lock` (advisory, `0600`, `O_NOFOLLOW`, regular file, owner/mode/`st_nlink` checks, never
  deleted) acquired by `run_server()` **before** the engine, migrations and application startup;
  database and lock directory ownership plus group/world-write rejection without mutating
  permissions; SQLite restricted to `sqlite+aiosqlite://` with a finite `timeout` in
  `0 … 2 147 483.647 s`; `uri`, `file:`, `mode`, `nolock`, `immutable`, `vfs`, `cache`, unknown and
  duplicated parameters rejected; conservative local-filesystem check via `/proc/self/mountinfo`;
  server exit codes **75** (lock held) and **78** (configuration error), leaving client CLI codes
  untouched.
- **Homologated platform:** **Linux ARM64** (this host) is homologated for the managed server.
  **Linux x86-64** is expected to work and is **pending a dedicated homologation run**; **WSL2** is
  pending homologation. **Native Windows and macOS** server support is future work. **Client CLI
  compatibility** is tracked separately — the client is pure loopback HTTP/SSE and does not inherit
  the server platform matrix.
- **Limitations (no unproven guarantees):** overlay and bind mounts are accepted but their locking
  semantics were not separately proven; network filesystems are rejected only when mountinfo
  identifies them, and any unidentifiable filesystem is refused as unverifiable; the check is
  Linux-only and does not exist on Windows/macOS. `create_app` embedded usage takes no lifetime lock
  and is outside the exclusivity contract; in-memory SQLite is rejected because the file-based
  migration lifespan cannot share it across connections. Homologation evidence is recorded in
  `docs/HOMOLOGATION.md` §11; automated tests are not a platform homologation.
