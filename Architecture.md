# Architecture — AI Cloud Cost Detective

This document describes the system architecture, components, data flows, and design decisions for AI Cloud Cost Detective.

---

## 1. System overview

AI Cloud Cost Detective is a three-tier application:

| Tier | Technology | Responsibility |
|------|------------|----------------|
| **Presentation** | React + Vite + TypeScript + Tailwind | Auth UI, dashboard, reports, history |
| **Application** | FastAPI (Python) | REST API, WebSocket, orchestration, JWT auth |
| **Data & integrations** | PostgreSQL, AWS CLI, OpenAI | Persistence, resource discovery, AI analysis |

```
                    ┌─────────────────────────────────────────┐
                    │           User Browser                   │
                    │  React SPA @ localhost:5173              │
                    └───────────────┬─────────────────────────┘
                                    │
              REST (JWT)            │            WebSocket
              /api/*              │            /ws/progress/{id}
                                    ▼
                    ┌─────────────────────────────────────────┐
                    │         FastAPI Backend                  │
                    │         @ localhost:8000                 │
                    │                                          │
                    │  ┌─────────┐ ┌──────────┐ ┌──────────┐  │
                    │  │  Auth   │ │ Scanner  │ │ Analyzer │  │
                    │  │  JWT    │ │ Pipeline │ │ OpenAI   │  │
                    │  └────┬────┘ └────┬─────┘ └────┬─────┘  │
                    │       │           │              │       │
                    │       ▼           ▼              ▼       │
                    │  ┌─────────────────────────────────┐   │
                    │  │         db.py (asyncpg)           │   │
                    │  └─────────────────────────────────┘   │
                    └───────────┬──────────────┬─────────────┘
                                │              │
                    ┌───────────▼───┐   ┌──────▼──────┐
                    │  PostgreSQL   │   │  OpenAI API │
                    │  (RDS/local)  │   │   gpt-4o    │
                    └───────────────┘   └─────────────┘
                                │
                    ┌───────────▼───────────────────────────┐
                    │  AWS CLI (one or more accounts)        │
                    │  aws group list                        │
                    │  aws resource list --resource-group …  │
                    └───────────────────────────────────────┘
```

---

## 2. Core components

### 2.1 Frontend (`frontend/`)

| Module | Role |
|--------|------|
| `App.tsx` | React Router, protected vs public routes |
| `auth.ts` | JWT storage in `localStorage` |
| `api.ts` | HTTP client with `Authorization: Bearer`, WebSocket helper |
| `pages/Dashboard.tsx` | Resource group selection, analysis trigger, progress |
| `pages/Report.tsx` | Analysis visualization |
| `pages/History.tsx` | Past runs from API |
| `components/ProgressTracker.tsx` | Animated WebSocket step list |

**Auth model:** Stateless JWT. No refresh token in v1; user re-logs in when token expires (default 60 minutes).

### 2.2 Backend (`backend/`)

| Module | Role |
|--------|------|
| `main.py` | FastAPI app, CORS, lifespan, routes, WebSocket manager |
| `aws_scanner.py` | Orchestrates boto3 multi-service scan or legacy AWS CLI |
| `aws_service_scanner.py` | Boto3 discovery for 30 AWS service categories |
| `ai_analyzer.py` | OpenAI chat completions with structured JSON output |
| `db.py` | Connection pool, schema migration-on-start, CRUD |

### 2.3 External services

| Service | Usage |
|---------|-------|
| **PostgreSQL** | Users, analysis history (JSONB full results) |
| **OpenAI** | Cost optimization reasoning and structured issues |
| **AWS (boto3)** | Multi-service resource inventory across 30 service categories |
| **AWS CLI** | Optional legacy mode (`AWS_SCANNER_MODE=cli`) |

---

## 3. Database schema

### `users`

| Column | Type | Notes |
|--------|------|-------|
| `id` | SERIAL PK | Internal user ID |
| `email` | VARCHAR(255) UNIQUE | Lowercased on insert |
| `password_hash` | VARCHAR(255) | bcrypt |
| `created_at` | TIMESTAMPTZ | Default NOW() |

### `analyses`

| Column | Type | Notes |
|--------|------|-------|
| `id` | UUID PK | Client-generated; matches WebSocket `analysis_id` |
| `user_id` | INTEGER FK | Owner |
| `resource_group` | VARCHAR(255) | Scanned group name |
| `resources_scanned` | INTEGER | Count after scan |
| `issues_found` | INTEGER | AI issue count |
| `estimated_savings` | TEXT | Human-readable, e.g. `USD 250.0/month` |
| `analysis_result` | JSONB | Full API response |
| `status` | VARCHAR(50) | `in_progress`, `completed`, `failed` |
| `created_at` | TIMESTAMPTZ | Default NOW() |

Tables are created on application startup via `CREATE TABLE IF NOT EXISTS`.

---

## 4. API design

### Authentication

- **Algorithm:** HS256 JWT via PyJWT  
- **Header:** `Authorization: Bearer <token>`  
- **Payload:** `{ "sub": "<user_id>", "exp": <unix> }`  
- **Protected routes:** `/api/resource-groups`, `/api/analyze`, `/api/history`  

### Analysis pipeline (`POST /api/analyze`)

```
1. Validate JWT → resolve user
2. INSERT analyses (status=in_progress)
3. WS: "Fetching resource groups..."
4. WS: "Scanning resources in <rg>..."
5. aws_scanner.analyze_resource_group(rg)  [thread pool]
6. WS: "Analyzing costs with AI..."
7. ai_analyzer.analyze_costs(scan_result)  [thread pool]
8. WS: "Storing results..."
9. UPDATE analyses with JSONB result
10. WS: "Analysis complete"
11. Return full JSON to client
```

Blocking I/O (AWS CLI, OpenAI) runs in `asyncio.to_thread()` so the event loop can still push WebSocket messages.

### WebSocket progress

- **Endpoint:** `/ws/progress/{analysis_id}`  
- **Pattern:** Client connects first; server broadcasts `{"message": "..."}`  
- **No auth on WS in v1** — `analysis_id` is an unguessable UUID; consider adding JWT query param in production  

---

## 5. AWS integration model

### Resource groups as the abstraction

A **resource group** is the unit of analysis. In a single-account setup, groups might be `prod`, `staging`, `dev`. In multi-account setups, groups are typically namespaced:

```
prod-account-123456789012-us-east-1
shared-services-987654321098-eu-west-1
```

The scanner does not embed account logic — it delegates to AWS CLI. Multi-account behavior is achieved through:

1. CLI profiles per account  
2. Resource group registry that lists groups across accounts  
3. IAM roles allowing cross-account read access  

See [docs/aws-multi-account-integration.md](./docs/aws-multi-account-integration.md).

### Normalized resource shape

Each resource from AWS CLI is normalized to:

```json
{
  "type": "ec2:instance",
  "name": "web-server-01",
  "location": "us-east-1",
  "sku": "t3.large",
  "tags": { "Environment": "prod", "CostCenter": "engineering" }
}
```

---

## 6. AI analysis model

- **Model:** `gpt-4o`  
- **Output:** JSON object (enforced via `response_format: json_object`)  
- **Issue types:** `over-provisioned`, `unused`, `misconfigured`  
- **Severity:** `high`, `medium`, `low`  
- **Per issue:** `fix_command` (AWS CLI)  

The analyzer receives the full normalized resource list and returns structured findings. Results are stored verbatim in PostgreSQL for history replay.

---

## 7. Security architecture

| Layer | Control |
|-------|---------|
| **Transport** | HTTPS in production (TLS termination at load balancer) |
| **Auth** | bcrypt passwords, JWT for API |
| **CORS** | Restricted to `http://localhost:5173` (configure for prod) |
| **AWS** | Least-privilege IAM; cross-account roles; no long-lived keys on app server when possible |
| **Secrets** | `.env` for `JWT_SECRET`, `OPENAI_API_KEY`, `DATABASE_URL` |
| **Database** | Parameterized queries via asyncpg |

### Production recommendations

- Rotate `JWT_SECRET` and use short token TTL + refresh flow  
- Run PostgreSQL on RDS with encryption at rest  
- Use AWS Secrets Manager for backend secrets  
- Add rate limiting on `/api/analyze`  
- Authenticate WebSocket connections  

---

## 8. Deployment topology

### Local development

```
localhost:5173  →  Vite dev server (frontend)
localhost:8000  →  uvicorn (backend)
localhost:5432  →  PostgreSQL
```

Or use `docker compose up` to run all three services together.

### Suggested production

```
┌─────────────┐     ┌─────────────┐     ┌─────────────┐
│  CloudFront │────►│   ALB       │────►│  ECS/EKS    │
│  + S3 (SPA) │     │             │     │  FastAPI    │
└─────────────┘     └──────┬──────┘     └──────┬──────┘
                           │                    │
                           │              ┌─────▼─────┐
                           │              │    RDS    │
                           │              │ PostgreSQL│
                           │              └───────────┘
                           │
                    WebSocket upgrade
                    supported on ALB
```

Frontend `API_BASE` and WebSocket URL must point to the production API host.

---

## 9. Scalability and limits

| Concern | Current behavior | Future improvement |
|---------|------------------|-------------------|
| Long analyses | Synchronous HTTP request | Background job queue (Celery/SQS) |
| Concurrent users | Single uvicorn worker | Multiple workers + shared WS (Redis pub/sub) |
| Large resource groups | Full payload to OpenAI | Chunking / summarization per service |
| Multi-account | Manual profile/group setup | Account registry table + profile resolver |

---

## 10. Related documents

- [README.md](./README.md) — Setup and API reference  
- [RequestFlow.md](./RequestFlow.md) — User journey steps ①–⑦  
- [docs/aws-multi-account-integration.md](./docs/aws-multi-account-integration.md) — Multi-account AWS guide  
