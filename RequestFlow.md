# Request Flow — AI Cloud Cost Detective

This document maps the end-to-end request lifecycle from user action to stored results and UI display (steps ① through ⑦).

---

## Flow diagram

```
┌──────────┐   ① Auth    ┌──────────┐   ② Load RGs   ┌──────────┐
│  User    │────────────►│ Frontend │───────────────►│ Backend  │
│ Browser  │◄────────────│          │◄───────────────│          │
└──────────┘   JWT       └────┬─────┘   JSON list    └──────────┘
                              │
                              │ ③ User clicks "Run Analysis"
                              │
                              ▼
                    ┌─────────────────┐
                    │ Connect WS      │
                    │ /ws/progress/id │
                    └────────┬────────┘
                             │
                             ▼
                    ┌─────────────────┐
                    │ POST /api/analyze│
                    │ + JWT + RG + id  │
                    └────────┬────────┘
                             │
         ┌───────────────────┼───────────────────┐
         ▼                   ▼                   ▼
    ④ AWS Scan          ⑤ AI Analysis       ⑥ Store DB
    aws_scanner         ai_analyzer          PostgreSQL
         │                   │                   │
         └───────────────────┴───────────────────┘
                             │
                             ▼
                    ⑦ Report + History
                    Frontend display
```

---

## Step ① — Authentication (Signup / Login)

**User action:** Opens `/signup` or `/login`, submits email and password.

**Frontend:**
- `POST /api/auth/signup` or `POST /api/auth/login`
- Stores `access_token` in `localStorage`
- Redirects to `/dashboard`

**Backend:**
- Validates input (email format, password min 8 chars for signup)
- bcrypt hash verification or creation (`db.py`)
- Issues JWT via PyJWT (`create_access_token`)

**Protected routes:** All subsequent API calls include `Authorization: Bearer <token>`.

---

## Step ② — Load resource groups

**User action:** Lands on Dashboard; resource groups load automatically.

**Frontend:**
- `GET /api/resource-groups` with JWT
- Populates dropdown selector

**Backend:**
- `get_current_user` dependency validates JWT
- `aws_scanner.list_resource_groups()` → `aws group list`
- Returns `{ "resource_groups": ["group-a", "group-b"] }`

**Errors:**
- `401` — invalid/missing JWT → redirect to login
- `503` — AWS CLI not installed
- `502` — AWS CLI failure

---

## Step ③ — Trigger analysis

**User action:** Selects resource group, clicks **Run Analysis**.

**Frontend sequence:**
1. Generate `analysis_id` (UUID v4)
2. Open WebSocket `ws://localhost:8000/ws/progress/{analysis_id}`
3. Wait for socket `open` event
4. `POST /api/analyze` with `{ resource_group, analysis_id }` and JWT

**Why WebSocket first:** Ensures the client is listening before the backend emits progress events.

---

## Step ④ — AWS resource scan

**Backend (inside `POST /api/analyze`):**

| Order | Action | Progress message |
|-------|--------|------------------|
| 1 | `create_analysis()` in DB | — |
| 2 | Broadcast | `"Fetching resource groups..."` |
| 3 | Broadcast | `"Scanning resources in <rg>..."` |
| 4 | `analyze_resource_group(rg)` | — |

**Scanner:**
```bash
aws resource list --resource-group <name> -o json
```

**Output normalized to:**
- `type`, `name`, `location`, `sku`, `tags`

**Frontend:** `ProgressTracker` animates steps as messages arrive.

---

## Step ⑤ — AI cost analysis

**Backend:**

| Order | Action | Progress message |
|-------|--------|------------------|
| 1 | `analyze_costs(scan_result)` | `"Analyzing costs with AI..."` |

**AI analyzer:**
- Builds prompt with resource JSON
- Calls OpenAI `gpt-4o` with JSON response schema
- Returns `summary`, `issues[]`, `estimated_savings`, `fix_commands[]`

**Issue fields:**
- `severity`: high / medium / low
- `issue_type`: over-provisioned / unused / misconfigured
- `fix_command`: per-issue AWS CLI command

---

## Step ⑥ — Persist results

**Backend:**

| Order | Action | Progress message |
|-------|--------|------------------|
| 1 | `save_analysis_result()` | `"Storing results..."` |
| 2 | Broadcast | `"Analysis complete"` |
| 3 | Return JSON response | — |

**Database update:**
- `resources_scanned`, `issues_found`, `estimated_savings`
- `analysis_result` (full JSONB)
- `status` = `completed`

On failure: `status` = `failed`, HTTP error returned.

---

## Step ⑦ — Report and history

### Report (immediate)

**Frontend:**
- Receives analysis JSON from `POST /api/analyze`
- Navigates to `/report` with `location.state.result`
- Renders summary cards, issues, fix commands

### History (later)

**User action:** Opens `/history`.

**Frontend:**
- `GET /api/history` with JWT
- Lists past analyses (resource group, date, issues, savings)
- Click row → `/report` with stored `analysis_result`

---

## WebSocket message format

```json
{ "message": "Scanning resources in prod-web..." }
```

**Expected sequence:**
1. `Fetching resource groups...`
2. `Scanning resources in <resource_group>...`
3. `Analyzing costs with AI...`
4. `Storing results...`
5. `Analysis complete`

---

## Error handling summary

| Stage | HTTP | User experience |
|-------|------|-----------------|
| Auth failure | 401 | Redirect to login |
| Invalid resource group | 404 | Error on dashboard |
| AWS CLI missing | 503 | Error message |
| OpenAI failure | 502 | Error message |
| DB failure | 500 | Error message |

---

## Multi-account note

When multiple AWS accounts are integrated, step ② returns groups from all configured accounts (e.g. `prod-acct-111-us-east-1`). Step ④ runs the scan against the account/profile associated with that group name.

See [docs/aws-multi-account-integration.md](./docs/aws-multi-account-integration.md).
