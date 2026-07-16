# AI Cloud Cost Detective

**Find unused AWS services. Delete what you are not using. Save money.**

AI Cloud Cost Detective scans your AWS accounts across **30 service categories**, detects **idle and unused resources** (stopped EC2, unattached EBS, zero-invocation Lambda, idle load balancers, and more), and produces an AI-powered report with **delete commands** and estimated savings.

Built with **React + FastAPI + PostgreSQL + OpenAI GPT-4o**. Deploy locally with Docker Compose or host on the **[InsForge AI platform](https://insforge.dev)**.

---

## What it does

| Capability | Description |
|------------|-------------|
| **Unused service detection** | Flags resources idle 30+ days — stopped EC2, unattached EBS, idle Lambda, zero-task ECS, unassociated Elastic IPs |
| **Delete recommendations** | Report section: *"Delete this service — you are not using it"* with runnable AWS CLI delete commands |
| **30 AWS services** | EC2, VPC, IAM, S3, EBS, EFS, Route 53, ALB/NLB, Auto Scaling, CloudWatch, CloudTrail, Config, Lambda, ECS, EKS, Fargate, ECR, RDS, DynamoDB, KMS, Secrets Manager, SSM, GuardDuty, Security Hub, WAF, Shield, CodePipeline, CodeBuild, CloudFormation, EventBridge |
| **AI cost analysis** | GPT-4o finds over-provisioning, misconfigurations, and wrong pricing tiers |
| **Multi-account AWS** | Cross-account IAM roles + CLI profiles (one profile per account) |
| **Live progress** | WebSocket step tracker during analysis |
| **History** | PostgreSQL-backed analysis history with full report replay |
| **JWT auth** | Signup, login, protected API routes |

---

## Sample report output

```
┌─────────────────────────────────────────────────────────────┐
│  UNUSED SERVICES — DELETE RECOMMENDED (4)                   │
├─────────────────────────────────────────────────────────────┤
│  i-0abc123  EC2  │  Idle 30+ days                          │
│  Reason: Instance stopped — not used for a long time         │
│  Delete: aws ec2 terminate-instances --instance-ids i-0... │
├─────────────────────────────────────────────────────────────┤
│  vol-0def456  EBS  │  Unattached                           │
│  Reason: Volume not attached — incurring storage charges     │
│  Delete: aws ec2 delete-volume --volume-id vol-0def456       │
└─────────────────────────────────────────────────────────────┘
```

---

## Quick start (Docker Compose)

```bash
git clone https://github.com/kirandevops262-spec/AI-Cloud-Cost-Detective.git
cd AI-Cloud-Cost-Detective

cp .env.example .env
# Set OPENAI_API_KEY, JWT_SECRET

docker compose up --build
```

| Service | URL |
|---------|-----|
| **App** | http://localhost:5173 |
| **API** | http://localhost:8000 |
| **API docs** | http://localhost:8000/docs |

1. Sign up at http://localhost:5173/signup  
2. Select resource group **`all-services`**  
3. Click **Run Analysis**  
4. Review **Unused Services — Delete Recommended**  

---

## Host on InsForge AI platform

[InsForge](https://insforge.dev) is an agent-native cloud platform (Postgres, compute, hosting, AI gateway).

| Layer | InsForge service |
|-------|------------------|
| Frontend | **Sites** → `https://<app>.insforge.site` |
| Backend | **Compute** (FastAPI container + WebSocket) |
| Database | **Postgres** |
| AI | OpenAI API or InsForge model gateway |

### Deploy frontend to InsForge

```bash
npx @insforge/cli login
npx @insforge/cli deployments env set VITE_API_URL "https://your-backend-url"
npx @insforge/cli deployments env set VITE_WS_URL "wss://your-backend-url"
npx @insforge/cli deployments deploy ./frontend
```

### Deploy backend

Deploy `backend/Dockerfile` to **InsForge Compute** with env vars: `DATABASE_URL`, `OPENAI_API_KEY`, `JWT_SECRET`, `CORS_ORIGINS`, AWS credentials.

**Full guide:** [docs/insforge-deployment.md](./docs/insforge-deployment.md)

---

## Configure multiple AWS accounts

The agent scans **one AWS account per `AWS_PROFILE`**. To cover multiple accounts:

### 1. AWS Organizations + cross-account IAM

Deploy `CostDetectiveReadRole` (read-only) in each member account. Allow your scanner account to `sts:AssumeRole`.

### 2. AWS CLI profiles (`~/.aws/config`)

```ini
[profile prod-account]
role_arn = arn:aws:iam::123456789012:role/CostDetectiveReadRole
source_profile = scanner-base
external_id = cost-detective-secret
region = us-east-1

[profile dev-account]
role_arn = arn:aws:iam::210987654321:role/CostDetectiveReadRole
source_profile = scanner-base
external_id = cost-detective-secret
region = us-west-2
```

### 3. Scan each account

Set `AWS_PROFILE` in `.env` and restart backend:

```bash
AWS_PROFILE=prod-account   # scan production
AWS_PROFILE=dev-account    # scan development
```

Verify:

```bash
aws sts get-caller-identity --profile prod-account
```

**Full guide:** [docs/aws-multi-account-integration.md](./docs/aws-multi-account-integration.md)

---

## Environment variables

### Backend (`backend/.env` or InsForge Compute)

| Variable | Required | Description |
|----------|----------|-------------|
| `OPENAI_API_KEY` | Yes | OpenAI API key |
| `DATABASE_URL` | Yes | PostgreSQL connection string |
| `JWT_SECRET` | Yes | JWT signing secret |
| `AWS_PROFILE` | No | AWS profile for multi-account |
| `AWS_DEFAULT_REGION` | No | Default region (`us-east-1`) |
| `AWS_SCANNER_MODE` | No | `boto3` (default) or `cli` |
| `AWS_SCAN_REGIONS` | No | e.g. `us-east-1,eu-west-1` |
| `AWS_SCAN_ALL_REGIONS` | No | `true` to scan all enabled regions |
| `AWS_IDLE_DAYS_THRESHOLD` | No | Days before unused flag (default `30`) |
| `CORS_ORIGINS` | Prod | e.g. `https://myapp.insforge.site` |

### Frontend (`frontend/.env` or InsForge Sites)

| Variable | Required | Description |
|----------|----------|-------------|
| `VITE_API_URL` | Prod | Backend URL e.g. `https://api.example.com` |
| `VITE_WS_URL` | Prod | WebSocket URL e.g. `wss://api.example.com` |

---

## How unused detection works

1. **Inventory scan** — boto3 lists resources across 30 AWS services  
2. **Usage analysis** — heuristics + CloudWatch metrics:
   - Stopped EC2 instances  
   - Unattached EBS volumes  
   - Lambda with 0 invocations (30 days)  
   - EC2 CPU &lt; 1% (30 days)  
   - ECS/Fargate services with 0 tasks  
   - Unassociated Elastic IPs  
   - Stopped RDS instances  
3. **AI report** — GPT-4o produces delete recommendations with:
   - Plain-English reason (*"not used for 30+ days"*)  
   - Severity (high / medium / low)  
   - Estimated monthly savings  
   - `aws ... delete` CLI command  

---

## API reference

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| `POST` | `/api/auth/signup` | No | Register |
| `POST` | `/api/auth/login` | No | Login → JWT |
| `GET` | `/api/resource-groups` | JWT | List resource groups |
| `POST` | `/api/analyze` | JWT | Scan + unused detection + AI analysis |
| `GET` | `/api/history` | JWT | Past analyses |
| `WS` | `/ws/progress/{analysis_id}` | No | Live progress |

### Analyze response (key fields)

```json
{
  "resource_group": "all-services",
  "resource_count": 142,
  "unused_count": 8,
  "services_detected": ["EC2", "EBS", "Lambda", "S3", "RDS"],
  "analysis": {
    "summary": "Found 8 unused resources costing ~$420/month...",
    "unused_services": [
      {
        "resource_name": "i-0abc123",
        "service": "EC2",
        "idle_days": 45,
        "reason": "Delete this instance — stopped and unused for 45+ days",
        "severity": "high",
        "estimated_monthly_savings": 85.0,
        "delete_command": "aws ec2 terminate-instances --instance-ids i-0abc123"
      }
    ],
    "issues": [...],
    "estimated_savings": { "monthly": 420.0, "annual": 5040.0, "currency": "USD" }
  }
}
```

---

## Project structure

```
AI-Cloud-Cost-Detective/
├── README.md
├── Architecture.md
├── RequestFlow.md
├── docker-compose.yml
├── docs/
│   ├── aws-multi-account-integration.md
│   └── insforge-deployment.md
├── backend/
│   ├── main.py                 # FastAPI + WebSocket + auth
│   ├── aws_scanner.py          # Scan orchestration
│   ├── aws_service_scanner.py  # 30-service boto3 discovery
│   ├── usage_analyzer.py       # Unused/idle detection
│   ├── ai_analyzer.py          # OpenAI GPT-4o analysis
│   ├── db.py                   # PostgreSQL
│   └── Dockerfile
└── frontend/
    ├── src/pages/              # Login, Dashboard, Report, History
    └── Dockerfile
```

---

## Manual setup (without Docker)

```bash
# Backend
cd backend && cp .env.example .env
pip install -r requirements.txt
uvicorn main:app --reload --port 8000

# Frontend
cd frontend && npm install && npm run dev
```

---

## Testing

```bash
cd backend && python3 test_e2e.py    # Integration test (mocked)
cd frontend && npm run build         # Production build
```

---

## Troubleshooting

| Problem | Fix |
|---------|-----|
| No unused services found | Ensure resources are stopped/idle 30+ days; set `AWS_IDLE_DAYS_THRESHOLD=7` for testing |
| Empty resource list | Check `aws sts get-caller-identity` and IAM read permissions |
| CORS on InsForge | Set `CORS_ORIGINS=https://your-app.insforge.site` on backend |
| WebSocket fails in prod | Use `wss://` in `VITE_WS_URL` |
| Wrong AWS account | Verify `AWS_PROFILE` in backend `.env` |

---

## Documentation

| Document | Purpose |
|----------|---------|
| [Architecture.md](./Architecture.md) | System design |
| [RequestFlow.md](./RequestFlow.md) | End-to-end flow |
| [docs/aws-multi-account-integration.md](./docs/aws-multi-account-integration.md) | Multi-account AWS setup |
| [docs/insforge-deployment.md](./docs/insforge-deployment.md) | InsForge hosting guide |

---

## Security notes

- Delete commands are **recommendations** — review before running in production  
- Use read-only IAM for scanning; separate elevated role for deletions  
- Never commit `.env` files with real credentials  
- Rotate `JWT_SECRET` and AWS `ExternalId` regularly  

---

## License

Apache-2.0 / see repository license. Adjust for your organization's policies before production use.
