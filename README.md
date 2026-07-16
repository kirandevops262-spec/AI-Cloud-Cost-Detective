# AI Cloud Cost Detective

AI Cloud Cost Detective is a full-stack application that scans AWS resources, identifies cost waste with OpenAI, and presents actionable optimization reports with AWS CLI fix commands.

The app combines a **React** frontend, a **FastAPI** backend, **AWS CLI** resource discovery, **OpenAI GPT-4o** analysis, **PostgreSQL** history, and **WebSocket** live progress updates.

---

## Table of contents

- [Features](#features)
- [Architecture](#architecture)
- [Request flow](#request-flow)
- [Prerequisites](#prerequisites)
- [Quick start](#quick-start)
- [Docker Compose (recommended)](#docker-compose-recommended)
- [Environment variables](#environment-variables)
- [API reference](#api-reference)
- [Frontend pages](#frontend-pages)
- [Multi-account AWS integration](#multi-account-aws-integration)
- [Project structure](#project-structure)
- [Testing](#testing)
- [Troubleshooting](#troubleshooting)
- [Documentation index](#documentation-index)

---

## Features

| Capability | Description |
|------------|-------------|
| **AWS resource scanning** | Detects 30 AWS service categories via boto3 (EC2, VPC, S3, Lambda, RDS, EKS, etc.) |
| **AI cost analysis** | GPT-4o detects over-provisioning, idle resources, and misconfigurations |
| **Actionable fixes** | Per-issue AWS CLI commands you can copy and run |
| **Live progress** | WebSocket step tracker during analysis |
| **JWT authentication** | Signup, login, and protected API routes |
| **Analysis history** | PostgreSQL-backed history with full report replay |
| **Multi-account ready** | Resource-group model supports one or many AWS accounts (see integration guide) |

---

## Architecture

High-level system design is documented in [Architecture.md](./Architecture.md).

```
┌─────────────┐     HTTPS/WS      ┌──────────────┐     subprocess     ┌──────────┐
│   React     │ ◄──────────────► │   FastAPI    │ ◄────────────────► │ AWS CLI  │
│  Frontend   │   JWT + REST     │   Backend    │                    │ (accounts)│
└─────────────┘                  └──────┬───────┘                    └──────────┘
                                        │
                         ┌──────────────┼──────────────┐
                         ▼              ▼              ▼
                   PostgreSQL      OpenAI API     WebSocket progress
```

---

## Request flow

End-to-end user and system flow (steps ①–⑦) is documented in [RequestFlow.md](./RequestFlow.md).

1. User signs up or logs in → JWT issued  
2. Dashboard loads resource groups  
3. User selects a group and starts analysis  
4. Backend scans AWS resources  
5. OpenAI analyzes costs  
6. Results stored in PostgreSQL  
7. Report displayed; history available for replay  

---

## Prerequisites

| Component | Version / notes |
|-----------|-----------------|
| **Python** | 3.11+ |
| **Node.js** | 18+ |
| **AWS CLI** | v2, configured with credentials |
| **PostgreSQL** | 14+ (local, RDS, or managed) |
| **OpenAI API key** | For GPT-4o analysis |

### AWS scanning

By default the backend uses **boto3** (`AWS_SCANNER_MODE=boto3`) to detect resources across these services:

`EC2`, `VPC`, `IAM`, `S3`, `EBS`, `EFS`, `Route 53`, `ALB/NLB`, `Auto Scaling`, `CloudWatch`, `CloudTrail`, `AWS Config`, `Lambda`, `ECS`, `EKS`, `Fargate`, `ECR`, `RDS`, `DynamoDB`, `KMS`, `Secrets Manager`, `SSM`, `GuardDuty`, `Security Hub`, `WAF`, `Shield`, `CodePipeline`, `CodeBuild`, `CloudFormation`, `EventBridge`

Set `AWS_SCAN_ALL_REGIONS=true` to scan every enabled region, or `AWS_SCAN_REGIONS=us-east-1,eu-west-1` for specific regions.

Legacy CLI mode (`AWS_SCANNER_MODE=cli`) uses `aws group list` and `aws resource list` if you have a custom CLI plugin.

Ensure your AWS credentials have read permissions — see [docs/aws-multi-account-integration.md](./docs/aws-multi-account-integration.md).

---

## Quick start

### 1. Clone and configure

```bash
git clone https://github.com/kirandevops262-spec/AI-Cloud-Cost-Detective.git
cd AI-Cloud-Cost-Detective
```

### 2. Backend

```bash
cd backend
cp .env.example .env
# Edit .env: OPENAI_API_KEY, DATABASE_URL, JWT_SECRET

python3 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# Create PostgreSQL database (example)
# createdb cost_detective

uvicorn main:app --reload --port 8000
```

API docs: http://localhost:8000/docs

### 3. Frontend

```bash
cd frontend
npm install
npm run dev
```

App: http://localhost:5173

### 4. First run

1. Open http://localhost:5173/signup  
2. Create an account  
3. Select an AWS resource group on the Dashboard  
4. Click **Run Analysis**  
5. Watch live progress → view report → check History  

---

## Docker Compose (recommended)

Docker Compose is **not required**, but it is the easiest way to run the full stack (PostgreSQL + backend + frontend) with one command.

### Why use Docker Compose?

| Benefit | Detail |
|---------|--------|
| **One-command startup** | No manual PostgreSQL install or venv setup |
| **Consistent environment** | Same versions across team members and CI |
| **AWS CLI included** | Backend image ships with AWS CLI v2 |
| **Credential mounting** | `~/.aws` mounted read-only for multi-account scanning |

### Run with Docker Compose

```bash
# From project root
cp .env.example .env
# Edit .env — set OPENAI_API_KEY and JWT_SECRET

docker compose up --build
```

| Service | URL |
|---------|-----|
| Frontend | http://localhost:5173 |
| Backend API | http://localhost:8000 |
| API docs | http://localhost:8000/docs |
| PostgreSQL | localhost:5432 |

### AWS credentials in Docker

The backend container mounts your local AWS config:

```
~/.aws → /root/.aws (read-only)
```

Configure profiles before starting (see [docs/aws-multi-account-integration.md](./docs/aws-multi-account-integration.md)):

```bash
aws configure list-profiles
docker compose up --build
```

### Useful commands

```bash
docker compose up -d          # Run in background
docker compose logs -f backend
docker compose down           # Stop services
docker compose down -v        # Stop and remove database volume
```

### Without Docker

You can still run services manually — see [Quick start](#quick-start) above.

---

## Environment variables

### Backend (`backend/.env`)

| Variable | Required | Description |
|----------|----------|-------------|
| `OPENAI_API_KEY` | Yes | OpenAI API key for GPT-4o |
| `DATABASE_URL` | Yes | PostgreSQL connection string, e.g. `postgresql://user:pass@localhost:5432/cost_detective` |
| `JWT_SECRET` | Yes | Secret for signing JWT tokens (use a long random string in production) |
| `AWS_PROFILE` | No | Default AWS CLI profile (optional; see multi-account guide) |
| `AWS_DEFAULT_REGION` | No | Default region when not set per profile |

### Frontend

The frontend targets `http://localhost:8000` by default (see `frontend/src/api.ts`). Change `API_BASE` for other environments.

---

## API reference

### Public endpoints

| Method | Path | Description |
|--------|------|-------------|
| `POST` | `/api/auth/signup` | Register `{ "email", "password" }` → JWT |
| `POST` | `/api/auth/login` | Login `{ "email", "password" }` → JWT |

### Protected endpoints (Bearer JWT required)

| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/api/resource-groups` | List AWS resource groups |
| `POST` | `/api/analyze` | Run scan + AI analysis |
| `GET` | `/api/history` | Past analyses for current user |

### WebSocket

| Path | Description |
|------|-------------|
| `ws://localhost:8000/ws/progress/{analysis_id}` | Live progress messages `{"message": "..."}` |

### Analyze request body

```json
{
  "resource_group": "prod-web-us-east-1",
  "analysis_id": "550e8400-e29b-41d4-a716-446655440000"
}
```

### Analyze response (abbreviated)

```json
{
  "resource_group": "prod-web-us-east-1",
  "resource_count": 12,
  "resources": [...],
  "analysis": {
    "summary": "...",
    "issues": [
      {
        "title": "Oversized EC2 instance",
        "description": "...",
        "severity": "high",
        "issue_type": "over-provisioned",
        "resource_name": "web-server-01",
        "resource_type": "ec2:instance",
        "estimated_monthly_savings": 85.0,
        "fix_command": "aws ec2 modify-instance-attribute ..."
      }
    ],
    "estimated_savings": { "monthly": 250.0, "annual": 3000.0, "currency": "USD" },
    "fix_commands": []
  }
}
```

---

## Frontend pages

| Route | Page | Description |
|-------|------|-------------|
| `/login` | Login | Email + password authentication |
| `/signup` | Signup | New user registration |
| `/dashboard` | Dashboard | Resource group selector, Run Analysis, progress tracker |
| `/report` | Report | Summary cards, issues, fix commands |
| `/history` | History | Past analyses; click to reopen report |

JWT is stored in `localStorage` under `access_token` and sent as `Authorization: Bearer <token>`.

---

## Multi-account AWS integration

To scan **multiple AWS accounts** for cost optimization:

1. **Organize accounts** with AWS Organizations (management + member accounts).  
2. **Create IAM roles** in each member account that a central scanner can assume.  
3. **Define resource groups per account** (or per account + environment + region).  
4. **Configure AWS CLI profiles** — one profile per account.  
5. **Register groups** so `aws group list` returns all account-scoped groups.  

**Full step-by-step guide:** [docs/aws-multi-account-integration.md](./docs/aws-multi-account-integration.md)

Topics covered in that guide:

- AWS Organizations and OU structure  
- Cross-account IAM roles and trust policies  
- Least-privilege IAM policies for cost scanning  
- AWS CLI `~/.aws/config` multi-profile setup  
- Resource group naming conventions (`<account>-<env>-<region>`)  
- Tagging strategy for cost attribution  
- Running the backend against multiple accounts  
- Security and credential rotation  

---

## Project structure

```
AI-Cloud-Cost-Detective/
├── README.md
├── Architecture.md
├── RequestFlow.md
├── docker-compose.yml       # Full stack: postgres + backend + frontend
├── .env.example             # Root env for docker compose
├── docs/
│   └── aws-multi-account-integration.md
├── backend/
│   ├── Dockerfile
│   ├── main.py              # FastAPI app, routes, WebSocket, auth
│   ├── aws_scanner.py         # AWS CLI subprocess integration
│   ├── ai_analyzer.py         # OpenAI GPT-4o cost analysis
│   ├── db.py                  # PostgreSQL pool, schema, queries
│   ├── requirements.txt
│   ├── .env.example
│   └── test_e2e.py            # Integration test (mocked)
└── frontend/
    ├── Dockerfile
    ├── src/
    │   ├── App.tsx            # Routes and auth guards
    │   ├── api.ts             # REST + WebSocket client
    │   ├── auth.ts            # JWT localStorage helpers
    │   ├── types.ts
    │   ├── pages/             # Login, Signup, Dashboard, Report, History
    │   └── components/        # Navbar, ProgressTracker
    ├── package.json
    ├── tailwind.config.js
    └── vite.config.ts
```

---

## Testing

### Backend integration test (mocked AWS / OpenAI / DB)

```bash
cd backend
pip install httpx
python3 test_e2e.py
```

### Frontend production build

```bash
cd frontend
npm run build
```

### Manual end-to-end test

1. Start backend and frontend (see Quick start).  
2. Signup → login → select resource group → run analysis.  
3. Confirm WebSocket progress updates.  
4. Verify report and history entry.  

---

## Troubleshooting

| Problem | Likely cause | Fix |
|---------|--------------|-----|
| `503` AWS CLI not installed | `aws` not on PATH | Install AWS CLI v2 |
| `401` on resource groups | Missing or expired JWT | Log in again |
| `500` DATABASE_URL | PostgreSQL not configured | Set `DATABASE_URL` in `.env` |
| `500` OPENAI_API_KEY | Missing API key | Set key in `.env` |
| Empty resource groups | Wrong profile or no groups defined | Check AWS credentials and `aws group list` |
| WebSocket not updating | Analysis started before WS connected | Frontend waits for socket open before POST |
| CORS errors | Frontend not on :5173 | Add origin to CORS in `backend/main.py` |

---

## Documentation index

| Document | Purpose |
|----------|---------|
| [Architecture.md](./Architecture.md) | System components, data model, security |
| [RequestFlow.md](./RequestFlow.md) | Step-by-step request lifecycle |
| [docs/aws-multi-account-integration.md](./docs/aws-multi-account-integration.md) | Multi-account AWS setup and operations |

---

## License

See repository license file (if present). Adjust for your organization's policies before production use.
