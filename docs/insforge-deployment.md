# InsForge AI Platform Deployment Guide

Deploy **AI Cloud Cost Detective** on [InsForge](https://insforge.dev) — the agent-native cloud platform with managed Postgres, compute, hosting, and AI model gateway.

---

## Architecture on InsForge

```
┌──────────────────────── InsForge Cloud ────────────────────────┐
│                                                                │
│  Sites (Vercel)          Compute (container)                  │
│  React Frontend    ───►  FastAPI Backend  ───►  AWS Accounts  │
│  *.insforge.site         WebSocket + API         (boto3 scan) │
│                                │                               │
│                                ▼                               │
│                         InsForge Postgres                      │
│                         (DATABASE_URL)                         │
│                                │                               │
│                                ▼                               │
│                         OpenAI / Model Gateway                 │
└────────────────────────────────────────────────────────────────┘
```

| Component | InsForge service | Notes |
|-----------|------------------|-------|
| **Frontend** | Sites (Deployments) | Vite React app → `https://<app>.insforge.site` |
| **Backend** | Compute | FastAPI + WebSocket (long-running container) |
| **Database** | Postgres | Users + analysis history |
| **AI** | Model Gateway or `OPENAI_API_KEY` | GPT-4o cost analysis |

---

## Prerequisites

1. [InsForge account](https://insforge.dev)
2. InsForge CLI: `npm install -g @insforge/cli` or use `npx @insforge/cli`
3. AWS credentials configured for scanning (IAM read role per account)
4. OpenAI API key (or InsForge model gateway key)

---

## Step 1 — Create InsForge project

1. Sign in at https://insforge.dev  
2. Create a new project (e.g. `ai-cloud-cost-detective`)  
3. Note your project URL and API keys from the dashboard  

Connect the CLI from your repo root:

```bash
npx @insforge/cli login
npx @insforge/cli projects connect
```

---

## Step 2 — Provision Postgres on InsForge

1. Open **Database** in the InsForge dashboard  
2. Create a PostgreSQL database  
3. Copy the connection string  

Set it for the backend:

```bash
npx @insforge/cli deployments env set DATABASE_URL "postgresql://user:pass@host:5432/dbname"
```

---

## Step 3 — Deploy the backend (Compute)

The FastAPI backend needs a **long-running container** (WebSockets + AWS scanning).

### Option A — InsForge Compute (recommended)

1. Open **Compute** in InsForge dashboard  
2. Create a service from `backend/Dockerfile`  
3. Set port **8000**  
4. Configure environment variables:

| Variable | Value |
|----------|-------|
| `DATABASE_URL` | InsForge Postgres connection string |
| `OPENAI_API_KEY` | Your OpenAI key (or model gateway key) |
| `JWT_SECRET` | Long random secret |
| `AWS_ACCESS_KEY_ID` | Scanner IAM access (or use instance role) |
| `AWS_SECRET_ACCESS_KEY` | Scanner IAM secret |
| `AWS_DEFAULT_REGION` | e.g. `us-east-1` |
| `AWS_SCANNER_MODE` | `boto3` |
| `AWS_IDLE_DAYS_THRESHOLD` | `30` |
| `CORS_ORIGINS` | `https://YOUR-APP.insforge.site` |

Or via CLI:

```bash
npx @insforge/cli deployments env set OPENAI_API_KEY "sk-..."
npx @insforge/cli deployments env set JWT_SECRET "your-production-secret"
npx @insforge/cli deployments env set CORS_ORIGINS "https://your-app.insforge.site"
```

5. Deploy the backend container (push `backend/Dockerfile` image via Compute UI or CI)

Note your backend public URL, e.g. `https://api-yourapp.insforge.compute` (exact URL from dashboard).

### Option B — Self-hosted backend + InsForge frontend only

Run backend on ECS/EC2/Railway and only host the frontend on InsForge Sites.

---

## Step 4 — Deploy the frontend (Sites)

InsForge Sites builds and hosts your Vite app at `https://<app-key>.insforge.site`.

### Configure frontend environment

Set **public** env vars (safe in browser — use `VITE_` prefix):

```bash
cd frontend

npx @insforge/cli deployments env set VITE_API_URL "https://your-backend-url:8000"
npx @insforge/cli deployments env set VITE_WS_URL "wss://your-backend-url:8000"
```

### Deploy

```bash
npx @insforge/cli deployments deploy ./frontend
```

The CLI will:
1. Upload source files  
2. Detect Vite framework  
3. Build on Vercel via InsForge  
4. Return live URL: `https://<app-key>.insforge.site`  

---

## Step 5 — Configure CORS on backend

Add your InsForge frontend URL to backend `CORS_ORIGINS`:

```bash
CORS_ORIGINS=https://your-app.insforge.site,http://localhost:5173
```

Restart the backend service after updating.

---

## Step 6 — Configure AWS multi-account scanning

On the **backend compute** environment, configure AWS credentials:

### Single account

```bash
AWS_ACCESS_KEY_ID=...
AWS_SECRET_ACCESS_KEY=...
AWS_DEFAULT_REGION=us-east-1
```

### Multiple accounts

Mount or inject `~/.aws/config` with cross-account profiles, or set `AWS_PROFILE` per deployment.

See [aws-multi-account-integration.md](./aws-multi-account-integration.md) for IAM roles and profile setup.

---

## Step 7 — Verify deployment

1. Open `https://your-app.insforge.site`  
2. Sign up / log in  
3. Select resource group `all-services`  
4. Run analysis  
5. Confirm report shows:
   - **Unused Services — Delete Recommended**
   - Delete commands for idle resources  
   - 30 AWS service categories detected  

---

## Environment variables reference

### Backend (Compute — secret)

| Variable | Required | Description |
|----------|----------|-------------|
| `DATABASE_URL` | Yes | InsForge Postgres URL |
| `OPENAI_API_KEY` | Yes | OpenAI or model gateway key |
| `JWT_SECRET` | Yes | JWT signing secret |
| `CORS_ORIGINS` | Yes | InsForge site URL |
| `AWS_PROFILE` | No | AWS CLI profile for multi-account |
| `AWS_SCANNER_MODE` | No | `boto3` (default) |
| `AWS_IDLE_DAYS_THRESHOLD` | No | Days before flagging unused (default 30) |
| `AWS_SCAN_REGIONS` | No | Comma-separated regions |

### Frontend (Sites — public)

| Variable | Required | Description |
|----------|----------|-------------|
| `VITE_API_URL` | Yes | Backend HTTPS URL |
| `VITE_WS_URL` | Yes | Backend WSS URL for progress |

---

## Custom domain (optional)

1. Open InsForge dashboard → **Sites** → **Domains**  
2. Add your domain (e.g. `costdetective.yourcompany.com`)  
3. Configure the CNAME record InsForge provides  
4. Update `CORS_ORIGINS` on the backend  

---

## Troubleshooting

| Issue | Fix |
|-------|-----|
| CORS error on InsForge site | Add exact `https://*.insforge.site` URL to `CORS_ORIGINS` |
| WebSocket fails | Use `wss://` in `VITE_WS_URL`; ensure Compute supports WebSocket upgrade |
| Empty AWS resources | Verify IAM credentials on Compute; check `AWS_PROFILE` |
| 500 DATABASE_URL | Confirm InsForge Postgres URL and network access from Compute |
| No unused services | Lower `AWS_IDLE_DAYS_THRESHOLD` or ensure CloudWatch read permissions |

---

## Related docs

- [README.md](../README.md)  
- [Architecture.md](../Architecture.md)  
- [aws-multi-account-integration.md](./aws-multi-account-integration.md)  
- [InsForge Docs — Sites](https://docs.insforge.dev/core-concepts/sites/overview)  
- [InsForge Docs — Deployments](https://docs.insforge.dev/core-concepts/deployments/architecture)  
