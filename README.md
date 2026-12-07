# AIO Chat — SSE Showcase

A React/TypeScript chat interface backed by FastAPI that renders replies as **real Server-Sent Events arrive over HTTP**. Stop a reply, reopen its saved partial text, inspect named events and exercise a provider-failure path.

![Completed conversation and stream inspector](docs/images/streaming-chat.jpg)

This focused portfolio extraction uses an explicit **scripted local provider**. The stream, cancellation and persistence are real; the text and source reference are fictional fixtures. No model key, paid API, external document, Entra tenant or cloud account is required.

## Run in two terminals

Requires Python **3.12**, Node.js **22.12+** (24 recommended), npm and network access for initial package installation. Run commands from the repository root.

Backend terminal:

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --require-hashes -r backend/requirements.txt
python -m uvicorn backend.app:app --host 127.0.0.1 --port 8376
```

Frontend terminal:

```sh
cd frontend
npm ci --ignore-scripts
npm run dev
```

Open **http://127.0.0.1:8375**. The Vite proxy forwards `/api` to the loopback backend. These documented ports match the backend's browser-origin allowlist. Stop both processes with `Ctrl+C`.

Only this demo's `backend/data/demo.sqlite` is created, with a local session, conversations and text. It is excluded from Git and the review archive. Records persist across ordinary restarts, so do not enter private client information. No existing AIO Chat database or user account is read.

## Two-minute walkthrough

1. Send the prefilled fictional hotel-service request. Watch the text and chunk counter update before the reply finishes.
2. Inspect the recent event timeline: the server sends `user`, `citations`, `delta`, then one terminal `done` or `error` event.
3. Select **Slow stream**, send another request and click **Stop generation**. The server saves the partial response and marks it `stopped`.
4. Reload the page or select a saved conversation. Previously saved text and its final status remain available.
5. Select **Simulated failure**. The reply ends with a visible failure and retained partial text; it never reports successful completion.

![Simulated failure retains the partial reply](docs/images/simulated-failure.jpg)

The example source is a fixed citation-shaped fixture, not a retrieval result. Displayed first-chunk timing is measured in the current local browser run, not a model latency benchmark.

## What I built

This is a narrow public-review version of my AIO Chat work. It demonstrates the parts relevant to a real-time product interface:

- **React UI:** incremental text rendering, status/error states, a source panel, scenario controls, saved conversations and an event inspector.
- **POST-based SSE reader:** `fetch` plus `ReadableStream`, incremental UTF-8 decoding, fragmented-frame buffering, CRLF handling and named-event dispatch. POST supports a request body and cancellation; a native GET-only `EventSource` is not used.
- **FastAPI streaming:** `StreamingResponse` emits typed event envelopes while text is produced. An explicit Stop endpoint requests cancellation, with the browser abort controller as fallback; client disconnect also closes the turn.
- **Persistence:** SQLite stores committed text chunks and terminal status. Restarted application instances mark previously running turns `interrupted`; they do not silently regenerate or automatically resume text generation.
- **Request boundaries:** strict input schemas, browser-origin and CSRF checks, opaque local session cookies, session-scoped history and a one-running-turn database constraint.
- **Verification:** parser edge cases, endpoint isolation/failure paths and actual loopback transport checks.

The original private application also includes Entra authentication, PostgreSQL, hosted model integrations, attachments and knowledge workflows. Those modules, credentials, deployment files and Git history are not included here. This is a focused adaptation, not a claim to reproduce the full private application or its deployment.

## Architecture

```mermaid
sequenceDiagram
  participant UI as React client
  participant API as FastAPI
  participant DB as Local SQLite
  UI->>API: POST prompt with demo session and CSRF token
  API->>DB: Create running turn, reject concurrent duplicate
  API-->>UI: user and fictional citations events
  loop Scripted text chunks
    API->>DB: Save next chunk
    API-->>UI: delta event
  end
  UI->>API: Optional Stop request
  API->>DB: Save stopped, completed or failed status
  API-->>UI: One terminal done or error
  UI->>API: Reload saved conversation
  API->>DB: Read session-scoped turns
  API-->>UI: Restored text and status
```

| File | Responsibility |
| --- | --- |
| `frontend/src/main.tsx` | Chat UI, request state, cancel flow and event inspector |
| `frontend/src/sse.ts` | Bounded UTF-8/SSE reader with terminal-event validation |
| `backend/app.py` | Local session, guarded conversation routes, stream and persistence |
| `frontend/src/sse.test.ts` | Fragmentation, Unicode, CRLF, invalid input and early EOF tests |
| `backend/test_app.py` | API, CSRF/session isolation, failure, schema and restart checks |
| `backend/transport_check.py` | Actual streaming, Stop, disconnect and restart smoke checks |

## Reproduce the checks

From the repository root, with the Python environment active:

```sh
python -m pytest backend -q
python backend/transport_check.py
cd frontend
npm test
npm run build
```

The transport check creates a temporary database and its own server on a free loopback port, then shuts it down and removes the temporary data. It does not use your running demo or its records. The ordinary API tests use temporary databases. Importing the backend module also initializes the ignored default demo database; no external data is used.

Local verification on 7 December 2026: **12 backend tests**, **12 SSE-reader tests**, **5 real-HTTP transport checks**, TypeScript checking and the production frontend build passed. Browser verification covered complete and failed streams, Stop and reload of saved partial text. GitHub Actions runs these automated checks on Python 3.12 and Node.js 22/24; current results are available in the repository's Actions tab.

## Scope and limitations

- Local, loopback demonstration only. The opaque session cookie is a demo isolation mechanism, not production identity, tenant administration or an authentication certification. Cookie security settings are for local HTTP.
- Host/origin/CSRF checks reduce accidental browser access; they are not a complete public-service security boundary. Do not expose these processes through a public tunnel or bind them to an external interface as a deployed application.
- Responses are deterministic and largely independent of the prompt. There is no live LLM, retrieval, WebSocket or WebRTC implementation in this bundle.
- SQLite writes each chunk for clarity, not high-throughput operation. No distributed workers, shared run ownership, queue, retention job or cross-device account sync is implemented. Run one API process.
- Partial text already committed is preserved. A crash between a database write and network delivery can leave a saved chunk that was not displayed; this is not exactly-once stream delivery.
- Starting another instance against the same database marks running turns interrupted; concurrent instances sharing that file are unsupported.
- Demo limits cap conversations and turns per browser session. They do not replace production quotas, abuse prevention, expiry enforcement or disk-capacity controls.
- Endpoint/parser checks do not constitute model-quality evaluation, load testing or a formal accessibility/security audit. The full transcript rerenders on text chunks; production UI performance should be profiled at realistic scale.

## Licence

This public source release is distributed under the [MIT licence](LICENSE). Third-party packages retain their own licences. No employer documents, original deployment configuration or private source Git history are included.
