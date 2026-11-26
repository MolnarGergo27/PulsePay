# PulsePay — Enterprise Fintech & Payment Processing API

[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115%2B-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![RabbitMQ](https://img.shields.io/badge/RabbitMQ-aio--pika-FF6600?logo=rabbitmq&logoColor=white)](https://www.rabbitmq.com/)
[![gRPC](https://img.shields.io/badge/gRPC-HTTP%2F2%20%2B%20Protobuf-244C5A?logo=grpc&logoColor=white)](#phase-5-hybrid-api-styles-grpc--graphql-bff)
[![GraphQL](https://img.shields.io/badge/GraphQL-Strawberry%20BFF-E10098?logo=graphql&logoColor=white)](#phase-5-hybrid-api-styles-grpc--graphql-bff)
[![Test Suite](https://img.shields.io/badge/pytest-E2E%20%7C%20respx%20%7C%20Locust-0A9EDC?logo=pytest&logoColor=white)](#quality-assurance--load-testing)

**PulsePay** is an enterprise-grade financial payment gateway, multi-currency account ledger, asynchronous clearing engine, and real-time fraud detection reference implementation built with **FastAPI**.

Engineered across five progressive architectural phases, the platform demonstrates strict financial data integrity (`Decimal` arithmetic & IBAN MOD 97-10 validation), OWASP API security (RBAC, BOLA/IDOR protection, idempotency keys, and PCI DSS log redaction), resilient event-driven settlement (RabbitMQ, Circuit Breaker state machines, SSE streaming, and HMAC-SHA256 webhooks), high-concurrency load verification, and polyglot API communication (**gRPC** over HTTP/2 + **GraphQL** Backend-for-Frontend).

---

## Table of Contents

- [Architecture Overview](#architecture-overview)
- [Key Architectural Capabilities](#key-architectural-capabilities)
  - [Phase 1: Core REST, Financial Validation & RFC 7807](#phase-1-core-rest-financial-validation--rfc-7807)
  - [Phase 2: Financial Security, Idempotency & PCI DSS Compliance](#phase-2-financial-security-idempotency--pci-dss-compliance)
  - [Phase 3: Asynchronous Settlement, Resilience & Real-Time Events](#phase-3-asynchronous-settlement-resilience--real-time-events)
  - [Phase 4: End-to-End Testing & High-Concurrency Load Benchmarking](#phase-4-end-to-end-testing--high-concurrency-load-benchmarking)
  - [Phase 5: Hybrid API Styles (gRPC & GraphQL BFF)](#phase-5-hybrid-api-styles-grpc--graphql-bff)
- [Project Structure](#project-structure)
- [Getting Started](#getting-started)
  - [Prerequisites](#prerequisites)
  - [Installation & Running the Services](#installation--running-the-services)
- [API Reference](#api-reference)
  - [Authentication](#authentication)
  - [Multi-Currency Accounts & FX Rates](#multi-currency-accounts--fx-rates)
  - [Transfers, Batch Processing & SSE Streaming](#transfers-batch-processing--sse-streaming)
  - [Webhook Subscriptions](#webhook-subscriptions)
  - [GraphQL BFF Gateway](#graphql-bff-gateway)
- [Quality Assurance & Load Testing](#quality-assurance--load-testing)
  - [Running the E2E Pytest Suite](#running-the-e2e-pytest-suite)
  - [500-User Locust Load Benchmark](#500-user-locust-load-benchmark)
- [Demo Credentials & Pre-Seeded Accounts](#demo-credentials--pre-seeded-accounts)

---

## Architecture Overview

```text
+---------------------------------------------------------------------------------------------------+
|                                      CLIENT APPLICATIONS                                          |
|   Merchant Backend (REST + Webhooks)   |   Web / Mobile App (GraphQL + SSE)   |   Admin Portal    |
+-------------------+-----------------------------------+--------------------------------+----------+
                    |                                   |                                |
                    v                                   v                                v
+---------------------------------------------------------------------------------------------------+
|                                   FASTAPI APPLICATION GATEWAY                                     |
|                                                                                                   |
|  [PCI DSS Log Masking] --> [SlidingWindowRateLimiter (429 + Retry-After)]                         |
|                                 |                                                                 |
|                                 +--> [JWT / RBAC & BOLA Enforcement]                              |
|                                 +--> [Idempotency Key Engine (202 Replay / 409 Conflict)]         |
|                                 +--> [RFC 7807 Problem Details Exception Handlers]                |
+-------------------+-----------------------------------+--------------------------------+----------+
                    |                                   |                                |
        +-----------+-----------+           +-----------+-----------+        +-----------+
        | REST v1 Routers       |           | GraphQL BFF (/graphql)|        | gRPC Client
        | - /auth, /accounts    |           | - Strawberry Schema   |        | (HTTP/2 Protobuf)
        | - /transfers, /batch  |           | - Aggregated Dashboard|        +-----+-----+
        | - /transfers/{id}/sse |           +-----------------------+              |
        | - /webhooks           |                                                  v
        +-----------+-----------+                                    +---------------------------+
                    |                                                | gRPC Fraud Detection      |
                    v                                                | Microservice (:50051)     |
        +-----------------------+                                    | - Real-Time Risk Scoring  |
        | RabbitMQ Broker       |                                    +---------------------------+
        | (aio-pika / Async)    |
        +-----------+-----------+
                    |
                    v
        +-----------------------------------+       +-----------------------------------+
        | Settlement Background Worker      |------>| External Clearing Bank            |
        | - Fund Reservation & Commit/Rollback      | (Protected by 3-State Circuit     |
        | - HMAC-SHA256 Webhook Dispatcher  |       |  Breaker: CLOSED/OPEN/HALF_OPEN)  |
        +-----------------------------------+       +-----------------------------------+
```

---

## Key Architectural Capabilities

### Phase 1: Core REST, Financial Validation & RFC 7807
- **Exact Financial Arithmetic & IBAN Verification:** Eliminates floating-point rounding errors by enforcing `Decimal` precision across all balances and transfer payloads, paired with ISO 13616 **IBAN MOD 97-10** checksum validation.
- **RFC 7807 Problem Details:** All validation failures (`422`), authorization denials (`403`), idempotency conflicts (`409`), and rate-limit breaches (`429`) serialize consistently as `application/problem+json` with structured error types and trace details.
- **Cursor-Based Pagination & Conditional Caching:** `GET /api/v1/transfers` implements opaque Base64 composite cursor pagination (`created_at`, `id`) for stable traversal under concurrent writes, while `GET /api/v1/accounts/rates` supports `ETag` and `If-None-Match` (`304 Not Modified`) caching.

### Phase 2: Financial Security, Idempotency & PCI DSS Compliance
- **JWT Authentication & Role-Based Access Control (RBAC):** Issues signed Bearer tokens (`USER` and `ADMIN` roles) with strict boundary enforcement.
- **BOLA / IDOR Protection:** Prevents Broken Object Level Authorization across all account, transfer, SSE stream, and GraphQL endpoints—standard users can only inspect or debit accounts where `owner_id == principal_id`.
- **Idempotency-Key Engine:** Requires an `Idempotency-Key` header on state-mutating transfer endpoints (`POST /api/v1/transfers` and `POST /api/v1/transfers/batch`). Replays identical requests with `202 Accepted` + `X-Idempotent-Replay: true` without double-charging, and rejects payload mismatches under the same key with `409 Conflict`.
- **PCI DSS Log Sanitization:** Custom logging filter automatically masks Primary Account Numbers (PANs), IBANs, bearer tokens, and sensitive secrets prior to log emission.

### Phase 3: Asynchronous Settlement, Resilience & Real-Time Events
- **Event-Driven Clearing via RabbitMQ (`aio-pika`):** Decouples HTTP request acceptance (`202 Accepted`) from external bank settlement. Funds are atomically moved from `available_balance` to `reserved_balance` upon ingestion and either committed or rolled back by the asynchronous worker.
- **Custom 3-State Circuit Breaker:** Protects the background settlement worker against cascading upstream clearing bank failures (`CLOSED` $\rightarrow$ `OPEN` after consecutive timeouts $\rightarrow$ `HALF_OPEN` recovery probing $\rightarrow$ `CLOSED`).
- **Server-Sent Events (SSE):** `GET /api/v1/transfers/{transfer_id}/stream` pushes real-time `status_update` events (`PENDING` $\rightarrow$ `PROCESSING` $\rightarrow$ `COMPLETED` / `FAILED`) over `text/event-stream`.
- **HMAC-SHA256 Signed Webhooks:** Dispatches event notifications (`transfer.completed`, `transfer.failed`) signed with `X-PulsePay-Timestamp` and `X-PulsePay-Signature` (`HMAC-SHA256`) so merchants can cryptographically verify payload authenticity and prevent replay attacks.
- **Sliding-Window Rate Limiter:** Enforces per-principal and per-IP request quotas (`20 req/min` anonymous, `60 req/min` authenticated), returning `429 Too Many Requests` with `Retry-After`, `X-RateLimit-Limit`, and `X-RateLimit-Remaining` headers.

### Phase 4: End-to-End Testing & High-Concurrency Load Benchmarking
- **Deterministic E2E & Fault-Injection Suite (`pytest` + `respx`):** Validates full transfer lifecycles, HMAC webhook signatures, idempotency replays/conflicts, upstream bank timeouts (`httpx.ReadTimeout`), Circuit Breaker state transitions, and rate limiting without external network dependencies.
- **500-User Load Testing (`Locust`):** Stress-tested under 500 concurrent virtual users (`20,503` total requests), confirming zero `500` errors and sub-60ms $p_{95}$ response latency.

### Phase 5: Hybrid API Styles (gRPC & GraphQL BFF)
- **gRPC Fraud Detection Microservice (`fraud_server.py`):** Offloads synchronous pre-settlement risk scoring to a dedicated **HTTP/2 + Protocol Buffers** service (`protos/fraud.proto`) on port `50051`. Evaluates high-value thresholds, high-risk reference keywords (`crypto`, `offshore`), and cross-currency transfers, rejecting `HIGH` risk transactions (`score >= 70`) with `422 Transfer Rejected by Fraud Detection` before any funds are reserved—while gracefully falling back if the microservice is unreachable.
- **GraphQL Gateway / Backend-for-Frontend (`/graphql`):** Powered by **Strawberry GraphQL**, allowing frontend clients to fetch the authenticated user's profile, all owned multi-currency accounts (with available/reserved/total balances), and recent transactions in a single BOLA-protected query.

---

## Project Structure

```text
PulsePay/
├── app/
│   ├── api/
│   │   └── v1/
│   │       ├── accounts.py          # Multi-currency account creation, listing & ETag FX rates
│   │       ├── auth.py              # JWT token issuance endpoint
│   │       ├── graphql_bff.py       # Strawberry GraphQL BFF schema, JWT context & dashboard resolver
│   │       ├── transfers.py         # Idempotent single/batch transfers, gRPC fraud hook & SSE stream
│   │       └── webhook.py           # Merchant webhook subscription management
│   ├── core/
│   │   ├── exceptions.py            # PulsePayException & RFC 7807 application/problem+json handlers
│   │   ├── logging_config.py        # PCI DSS sensitive data masking filter & logger setup
│   │   ├── rate_limiter.py          # SlidingWindowRateLimiter & HTTP middleware
│   │   └── security.py              # JWT creation/decoding, RBAC & BOLA principal dependencies
│   ├── schemas/
│   │   ├── account.py               # AccountCreate, AccountResponse & IBAN MOD 97-10 validator
│   │   ├── transfer.py              # TransferCreate, BatchTransferCreate, PaginatedTransfers
│   │   └── webhook.py               # WebhookCreate & WebhookResponse schemas
│   ├── services/
│   │   ├── broker.py                # RabbitMQ (aio-pika) connection & event publisher
│   │   ├── fraud_client.py          # Async gRPC client with timeout & graceful fallback
│   │   ├── fraud_pb2.py             # Generated Protocol Buffers message classes
│   │   ├── fraud_pb2_grpc.py        # Generated gRPC client/server stubs
│   │   ├── pagination.py            # Base64 composite cursor encoder/decoder
│   │   ├── store.py                 # Thread-safe in-memory ledger, idempotency & webhook store
│   │   ├── webhook_dispatcher.py    # HMAC-SHA256 payload signer & async HTTP dispatcher
│   │   └── worker.py                # Settlement consumer, Circuit Breaker & ledger commit/rollback
│   └── main.py                      # FastAPI application entrypoint, lifespan & router wiring
├── protos/
│   └── fraud.proto                  # Protocol Buffers contract for FraudDetectionService
├── tests/
│   └── test_e2e_pulsepay.py         # E2E pytest suite (lifecycle, HMAC, idempotency, respx CB, 429)
├── fraud_server.py                  # Standalone gRPC Fraud Detection microservice (port 50051)
└── locustfile.py                    # 500-user Locust load testing suite
```

---

## Getting Started

### Prerequisites
- **Python 3.11+** (tested on Python 3.14)
- **RabbitMQ** *(optional for local E2E testing; required for live async worker consumption)*

### Installation & Running the Services

1. **Create and activate a virtual environment:**
   ```bash
   python -m venv .venv
   # Windows (PowerShell)
   .venv\Scripts\Activate.ps1
   # Linux / macOS
   source .venv/bin/activate
   ```

2. **Install dependencies:**
   ```bash
   pip install fastapi uvicorn pydantic aio-pika httpx grpcio grpcio-tools "strawberry-graphql[fastapi]" pytest pytest-asyncio respx locust
   ```

3. *(Optional)* **Regenerate gRPC stubs from `protos/fraud.proto`:**
   ```bash
   python -m grpc_tools.protoc -I protos --python_out=app/services --grpc_python_out=app/services protos/fraud.proto
   ```

4. **Start the gRPC Fraud Detection Microservice (Terminal 1):**
   ```bash
   python fraud_server.py
   ```
   *Listens on `127.0.0.1:50051` over HTTP/2.*

5. **Start the FastAPI Application Server (Terminal 2):**
   ```bash
   python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
   ```
   - Interactive REST Docs (Swagger UI): `http://127.0.0.1:8000/docs`
   - Interactive GraphQL Playground (GraphiQL): `http://127.0.0.1:8000/graphql`

---

## API Reference

### Authentication

| Method | Endpoint | Auth | Description |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/v1/auth/token` | Public *(Rate Limited)* | Authenticates credentials and returns a signed JWT `access_token` |

### Multi-Currency Accounts & FX Rates

| Method | Endpoint | Auth | Description |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/v1/accounts` | Bearer JWT | Opens a new multi-currency account with IBAN MOD 97-10 checksum validation (`201 Created`) |
| `GET` | `/api/v1/accounts` | Bearer JWT | Lists accounts visible to the principal (BOLA-filtered for `USER`, full view for `ADMIN`) |
| `GET` | `/api/v1/accounts/rates` | Public | Returns live FX exchange rates with `ETag` / `If-None-Match` (`304 Not Modified`) support |

### Transfers, Batch Processing & SSE Streaming

| Method | Endpoint | Headers / Auth | Description |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/v1/transfers` | Bearer JWT + `Idempotency-Key` | Runs gRPC fraud evaluation, reserves funds, and publishes to RabbitMQ (`202 Accepted`) |
| `POST` | `/api/v1/transfers/batch` | Bearer JWT + `Idempotency-Key` | Atomically validates and schedules a batch of transfers (`202 Accepted`) |
| `GET` | `/api/v1/transfers` | Bearer JWT | Cursor-paginated transfer history (`limit`, `cursor`) |
| `GET` | `/api/v1/transfers/{transfer_id}/stream` | Bearer JWT | Real-time Server-Sent Events (`text/event-stream`) stream of transfer status transitions |

### Webhook Subscriptions

| Method | Endpoint | Auth | Description |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/v1/webhooks` | Bearer JWT | Registers an HTTPS callback URL, signing secret, and subscribed event types (`201 Created`) |
| `GET` | `/api/v1/webhooks` | Bearer JWT | Lists active webhook subscriptions owned by the authenticated user |

### GraphQL BFF Gateway

| Method | Endpoint | Auth | Description |
| :--- | :--- | :--- | :--- |
| `POST` | `/graphql` | Bearer JWT | Executes GraphQL queries (e.g., `dashboard(recentLimit: 5)`) aggregating profile, accounts, and recent transfers |

**Example GraphQL BFF Query:**
```graphql
query {
  dashboard(recentLimit: 5) {
    userId
    role
    accounts {
      id
      iban
      currency
      availableBalance
      reservedBalance
      totalBalance
    }
    recentTransfers {
      id
      status
      amount
      currency
      reference
      createdAt
    }
  }
}
```

---

## Quality Assurance & Load Testing

### Running the E2E Pytest Suite

Execute the automated end-to-end test suite (covering settlement lifecycles, HMAC-SHA256 webhook signatures, idempotency replays/conflicts, `respx`-mocked clearing bank timeouts, Circuit Breaker transitions, and `429` rate limiting):

```bash
python -m pytest -v
```

### 500-User Locust Load Benchmark

With the FastAPI server running on `http://127.0.0.1:8000`, run the headless 500-user benchmark:

```bash
locust -f locustfile.py --headless -u 500 -r 50 -t 30s --host http://127.0.0.1:8000
```

**Verified Benchmark Results (500 concurrent virtual users, 30s run):**
- **Total Requests Processed:** `20,503` requests (`0` server errors)
- **Median Latency ($p_{50}$):** `5 ms`
- **95th Percentile Latency ($p_{95}$):** `57 ms` (`47 ms` on `POST /api/v1/transfers`)
- **99th Percentile Latency ($p_{99}$):** `180 ms`
- **Rate Limiter Enforcement:** Verified immediate `429 Too Many Requests` + `Retry-After` protection under burst concurrency without CPU or event-loop degradation.

---

## Demo Credentials & Pre-Seeded Accounts

The in-memory ledger (`app/services/store.py`) and authentication service ship with pre-seeded principals and accounts for immediate local testing:

| Principal / Entity | Username / ID | Password / IBAN | Role / Initial Balance |
| :--- | :--- | :--- | :--- |
| **Standard User 1** | `user_101` | `pass101` | `USER` |
| **Standard User 2** | `user_102` | `pass102` | `USER` |
| **Platform Admin** | `admin` | `admin123` | `ADMIN` (unrestricted visibility) |
| **Account `acc_1`** | Owner: `user_101` | `HU42117730161111101800000000` | `500,000.00 HUF` |
| **Account `acc_2`** | Owner: `user_102` | `HU93116000060000000012345676` | `100,000.00 HUF` |
| **Account `acc_3`** | Owner: `user_101` | `DE89370400440532013000` | `2,500.00 EUR` |