# Multi-Account AWS Integration Guide

This guide explains how to connect **multiple AWS cloud accounts** to AI Cloud Cost Detective so you can discover services and run cost optimization analysis across your entire organization.

---

## Table of contents

1. [Overview](#1-overview)
2. [Recommended account structure](#2-recommended-account-structure)
3. [Prerequisites](#3-prerequisites)
4. [Step 1 — AWS Organizations setup](#4-step-1--aws-organizations-setup)
5. [Step 2 — IAM roles for cross-account scanning](#5-step-2--iam-roles-for-cross-account-scanning)
6. [Step 3 — Resource groups per account](#6-step-3--resource-groups-per-account)
7. [Step 4 — Tagging strategy for cost optimization](#7-step-4--tagging-strategy-for-cost-optimization)
8. [Step 5 — AWS CLI multi-profile configuration](#8-step-5--aws-cli-multi-profile-configuration)
9. [Step 6 — Connect accounts to the detective backend](#9-step-6--connect-accounts-to-the-detective-backend)
10. [Step 7 — Verify discovery](#10-step-7--verify-discovery)
11. [Step 8 — Run analysis from the UI](#11-step-8--run-analysis-from-the-ui)
12. [IAM policy reference](#12-iam-policy-reference)
13. [Security best practices](#13-security-best-practices)
14. [Operational runbook](#14-operational-runbook)
15. [Troubleshooting](#15-troubleshooting)
16. [Future enhancements](#16-future-enhancements)

---

## 1. Overview

### How the detective discovers resources

AI Cloud Cost Detective does **not** call AWS APIs directly from Python. It shells out to the **AWS CLI**:

```bash
aws group list
aws resource list --resource-group <name> -o json
```

For **multiple accounts**, you need:

| Layer | Purpose |
|-------|---------|
| **AWS Organizations** | Central governance across accounts |
| **Cross-account IAM roles** | Secure read-only access from a scanner identity |
| **Resource groups** | Logical bundles of resources to analyze (per account, env, or region) |
| **AWS CLI profiles** | One profile per account (or assume-role chain) |
| **Group registry** | `aws group list` returns groups from all connected accounts |

### Mental model

```
Management Account
       │
       ├── Member Account A (prod)  ──► Resource Groups: prod-a-us-east-1, prod-a-eu-west-1
       ├── Member Account B (dev)   ──► Resource Groups: dev-b-us-east-1
       └── Member Account C (shared)──► Resource Groups: shared-c-global
```

Each resource group name appears in the Dashboard dropdown. Selecting a group scans **only the resources in that group** (typically one account + scope).

---

## 2. Recommended account structure

### AWS Organizations layout

```
Root
├── Security OU
│   ├── Log Archive Account
│   └── Audit Account
├── Infrastructure OU
│   ├── Shared Services Account
│   └── Network Account
└── Workloads OU
    ├── Production Account(s)
    ├── Staging Account(s)
    └── Development Account(s)
```

### Naming convention for resource groups

Use a consistent pattern so operators can identify account and scope from the UI:

```
<environment>-<account-alias>-<account-id>-<region>
```

**Examples:**

| Resource group name | Account | Scope |
|---------------------|---------|-------|
| `prod-payments-123456789012-us-east-1` | Payments prod | us-east-1 |
| `dev-platform-210987654321-us-west-2` | Platform dev | us-west-2 |
| `shared-network-555555555555-all` | Network shared | All regions |

---

## 3. Prerequisites

Before integrating accounts, ensure you have:

- [ ] **AWS Organizations** enabled with all target accounts joined  
- [ ] **AWS CLI v2** installed on the backend host ([install guide](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html))  
- [ ] **Admin or CloudFormation deploy access** in each member account (one-time IAM setup)  
- [ ] **Resource group tooling** that supports `aws group list` and `aws resource list`  
- [ ] **Tagging standards** applied to billable resources (see [Section 7](#7-step-4--tagging-strategy-for-cost-optimization))  
- [ ] **AI Cloud Cost Detective backend** running with valid `DATABASE_URL` and `OPENAI_API_KEY`  

---

## 4. Step 1 — AWS Organizations setup

### 4.1 Enable Organizations

If not already enabled:

1. Sign in to your **management account**.  
2. Open **AWS Organizations** → **Create organization**.  
3. Choose **All features** (required for cross-account IAM and SCPs).  
4. Invite or create member accounts for each environment.  

### 4.2 Create Organizational Units (OUs)

Group accounts by function (Security, Infrastructure, Workloads) to apply Service Control Policies (SCPs) consistently.

### 4.3 Enable trusted access (recommended)

Enable these organization services as needed:

| Service | Why |
|---------|-----|
| **AWS CloudTrail** | Audit API calls across accounts |
| **AWS Config** | Resource configuration history (complements cost analysis) |
| **Cost and Usage Reports** | Billing data export for validation |
| **StackSets** | Deploy IAM roles to all accounts from management account |

### 4.4 Create a dedicated scanner account (recommended)

Create a **Cost Detective Scanner** account under the Security or Infrastructure OU. This account:

- Hosts the IAM user/role the backend uses to assume roles in member accounts  
- Avoids running scans from personal or production workload accounts  
- Centralizes CloudTrail logs for scan activity  

---

## 5. Step 2 — IAM roles for cross-account scanning

### 5.1 Architecture

```
┌─────────────────────────┐
│  Cost Detective Backend │
│  (EC2/ECS/on-prem)      │
└───────────┬─────────────┘
            │ uses credentials for
            ▼
┌─────────────────────────┐
│  Scanner IAM Principal   │
│  (scanner account)       │
└───────────┬─────────────┘
            │ sts:AssumeRole
            ▼
┌─────────────────────────┐     ┌─────────────────────────┐
│ CostDetectiveReadRole    │     │ CostDetectiveReadRole    │
│ in Account A             │     │ in Account B             │
└─────────────────────────┘     └─────────────────────────┘
```

### 5.2 Create the read role in each member account

Deploy this role in **every account** you want to scan. Replace placeholders:

- `MANAGEMENT_OR_SCANNER_ACCOUNT_ID` — account ID allowed to assume this role  
- `EXTERNAL_ID` — unique secret per environment (recommended)

**Trust policy** (`CostDetectiveReadRole`):

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Principal": {
        "AWS": "arn:aws:iam::MANAGEMENT_OR_SCANNER_ACCOUNT_ID:root"
      },
      "Action": "sts:AssumeRole",
      "Condition": {
        "StringEquals": {
          "sts:ExternalId": "cost-detective-EXTERNAL_ID"
        }
      }
    }
  ]
}
```

**Permissions policy** — see [Section 12](#12-iam-policy-reference) for the full least-privilege policy.

Role name (consistent across accounts): `CostDetectiveReadRole`  
Role ARN pattern: `arn:aws:iam::<ACCOUNT_ID>:role/CostDetectiveReadRole`

### 5.3 Deploy with CloudFormation StackSets (all accounts at once)

From the management account, create a StackSet with:

- The trust policy above  
- The read-only permissions policy  
- `CAPABILITY_NAMED_IAM`  

Target all accounts in your Workloads OU. This avoids manual role creation per account.

### 5.4 Create scanner principal in the scanner account

Create an IAM role or user used **only** by the Cost Detective backend:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": "sts:AssumeRole",
      "Resource": "arn:aws:iam::*:role/CostDetectiveReadRole"
    }
  ]
}
```

Attach this policy to `CostDetectiveScannerRole` in the scanner account. The backend EC2 instance or task role should assume `CostDetectiveScannerRole` — not use long-lived access keys when possible.

---

## 6. Step 3 — Resource groups per account

Resource groups define **what gets scanned** when a user picks a name in the Dashboard.

### 6.1 Option A — AWS Resource Groups (Tag Editor)

AWS native [Resource Groups](https://docs.aws.amazon.com/ARG/latest/userguide/welcome.html) filter by tags or CloudFormation stacks.

**Example:** Create a group in Account A for all EC2 and RDS in production:

1. Open **Resource Groups & Tag Editor** in Account A.  
2. Create group **prod-a-us-east-1**.  
3. Resource types: `AWS::EC2::Instance`, `AWS::RDS::DBInstance`, `AWS::S3::Bucket`, etc.  
4. Tag filter: `Environment=prod`, `Region=us-east-1` (if using tag-based regions).  

Repeat per account and region you want to analyze separately.

### 6.2 Option B — Custom `aws group` CLI plugin

If your organization uses a custom CLI plugin for `aws group list` / `aws resource list`:

1. Register each account's groups in a central index (DynamoDB, S3 manifest, or aggregated config).  
2. Ensure `aws group list --profile <profile>` returns groups for that account.  
3. Use a wrapper script to merge lists from all profiles (see [Section 9](#9-step-6--connect-accounts-to-the-detective-backend)).  

### 6.3 Minimum groups to create per account

For meaningful cost analysis, include at least:

| AWS service | Why it matters for cost |
|-------------|-------------------------|
| **EC2** | Over-provisioned instance types, idle instances |
| **EBS** | Unattached volumes |
| **RDS** | Oversized instances, unused databases |
| **S3** | Infrequent access tiering, incomplete multipart uploads |
| **Lambda** | Over-allocated memory |
| **ElastiCache** | Idle clusters |
| **NAT Gateway / ELB** | Expensive networking assets |
| **EKS / ECS** | Underutilized container infrastructure |

---

## 7. Step 4 — Tagging strategy for cost optimization

Consistent tags make resource groups reliable and improve AI analysis quality.

### Required tags (recommended)

| Tag key | Example values | Purpose |
|---------|------------------|---------|
| `Environment` | `prod`, `staging`, `dev` | Scope analyses by environment |
| `CostCenter` | `engineering`, `finance` | Chargeback reporting |
| `Owner` | `team-platform@company.com` | Accountability |
| `Application` | `payments-api` | Group related resources |
| `AutoShutdown` | `true` / `false` | Flag dev resources for idle detection |

### Tag policies

Use **AWS Organizations Tag Policies** to enforce required tags on supported resource types. Non-compliant resources won't appear in tag-based resource groups until fixed.

### Cost allocation tags

Activate cost allocation tags in the **Billing console** (management account) so estimated savings from the AI analyzer can be validated against AWS Cost Explorer.

---

## 8. Step 5 — AWS CLI multi-profile configuration

Configure one profile per member account on the **backend host** (or scanner host).

### 8.1 `~/.aws/config`

```ini
[profile cost-detective-scanner]
role_arn = arn:aws:iam::SCANNER_ACCOUNT_ID:role/CostDetectiveScannerRole
source_profile = cost-detective-base
region = us-east-1

[profile cost-detective-base]
# Use on EC2 with instance profile, or:
# aws_access_key_id = ...
# aws_secret_access_key = ...

[profile prod-payments]
role_arn = arn:aws:iam::123456789012:role/CostDetectiveReadRole
source_profile = cost-detective-scanner
external_id = cost-detective-EXTERNAL_ID
region = us-east-1

[profile dev-platform]
role_arn = arn:aws:iam::210987654321:role/CostDetectiveReadRole
source_profile = cost-detective-scanner
external_id = cost-detective-EXTERNAL_ID
region = us-west-2

[profile shared-network]
role_arn = arn:aws:iam::555555555555:role/CostDetectiveReadRole
source_profile = cost-detective-scanner
external_id = cost-detective-EXTERNAL_ID
region = us-east-1
```

### 8.2 Verify each profile

```bash
aws sts get-caller-identity --profile prod-payments
aws group list --profile prod-payments
aws resource list --resource-group prod-payments-123456789012-us-east-1 -o json --profile prod-payments
```

Repeat for every account profile.

### 8.3 Account registry file (recommended)

Maintain `~/.aws/cost-detective-accounts.json`:

```json
{
  "accounts": [
    {
      "alias": "prod-payments",
      "account_id": "123456789012",
      "profile": "prod-payments",
      "default_region": "us-east-1",
      "resource_group_prefix": "prod-payments-123456789012"
    },
    {
      "alias": "dev-platform",
      "account_id": "210987654321",
      "profile": "dev-platform",
      "default_region": "us-west-2",
      "resource_group_prefix": "dev-platform-210987654321"
    }
  ]
}
```

Use this file for automation scripts and documentation — keep it in sync when accounts are added or removed.

---

## 9. Step 6 — Connect accounts to the detective backend

The backend (`aws_scanner.py`) currently invokes `aws` without a `--profile` flag. For multi-account support, choose one of these approaches:

### Approach A — Aggregator wrapper script (no code change)

Create `/usr/local/bin/aws` wrapper (or PATH entry ahead of real AWS CLI) that:

1. For `group list`: loops all profiles in the registry, runs `aws group list --profile X`, merges and deduplicates names.  
2. For `resource list --resource-group NAME`: parses account prefix from group name, selects the correct `--profile`, forwards the command.  

**Example aggregator logic (bash sketch):**

```bash
#!/bin/bash
REGISTRY="$HOME/.aws/cost-detective-accounts.json"

if [[ "$1" == "group" && "$2" == "list" ]]; then
  # Merge group lists from all profiles
  ...
elif [[ "$1" == "resource" && "$2" == "list" ]]; then
  GROUP="$4"  # after --resource-group
  PROFILE=$(resolve_profile_from_group "$GROUP")
  exec /usr/local/bin/aws.real "$@" --profile "$PROFILE"
fi
exec /usr/local/bin/aws.real "$@"
```

Point the backend server `PATH` to this wrapper.

### Approach B — Environment variable per deployment

Run **one backend instance per account** with:

```bash
export AWS_PROFILE=prod-payments
uvicorn main:app --port 8001
```

Use a reverse proxy or separate frontend API URLs per account. Suitable for large enterprises with strict network isolation.

### Approach C — Extend `aws_scanner.py` (code change)

Add optional profile support:

```python
# aws_scanner.py — future enhancement
import os

def _aws_base_args() -> list[str]:
    args = []
    profile = os.getenv("AWS_PROFILE")
    if profile:
        args.extend(["--profile", profile])
    return args
```

For multi-account in one process, pass `profile` derived from resource group name via an account resolver function.

**Recommended for most teams:** Approach A (aggregator wrapper) + account registry JSON.

---

## 10. Step 7 — Verify discovery

Run this checklist before using the UI:

```bash
# 1. Identity check per account
for profile in prod-payments dev-platform shared-network; do
  echo "=== $profile ==="
  aws sts get-caller-identity --profile "$profile"
done

# 2. List all groups (via your aggregator or per profile)
aws group list

# 3. Sample resource list per group
aws resource list --resource-group prod-payments-123456789012-us-east-1 -o json | jq '.resources | length'

# 4. Backend health
curl -s http://localhost:8000/docs

# 5. Authenticated API test (replace TOKEN)
curl -H "Authorization: Bearer TOKEN" http://localhost:8000/api/resource-groups
```

Expected: `resource_groups` array contains groups from **all** integrated accounts.

---

## 11. Step 8 — Run analysis from the UI

1. Sign in at http://localhost:5173  
2. Open **Dashboard** — dropdown shows groups from all accounts  
3. Select e.g. `prod-payments-123456789012-us-east-1`  
4. Click **Run Analysis**  
5. Watch WebSocket progress  
6. Review report: issues tagged `over-provisioned`, `unused`, `misconfigured`  
7. Open **History** — confirm entry persisted with correct `resource_group`  

### Validating savings estimates

Compare AI `estimated_monthly_savings` with:

- **AWS Cost Explorer** → Rightsizing recommendations  
- **AWS Compute Optimizer** → EC2/Lambda suggestions  
- **Trusted Advisor** (if available on your support plan)  

---

## 12. IAM policy reference

### CostDetectiveReadRole — read-only scanning policy

The boto3 scanner detects: EC2, VPC, IAM, S3, EBS, EFS, Route 53, ALB/NLB, Auto Scaling,
CloudWatch, CloudTrail, Config, Lambda, ECS, EKS, Fargate, ECR, RDS, DynamoDB, KMS,
Secrets Manager, SSM, GuardDuty, Security Hub, WAF, Shield, CodePipeline, CodeBuild,
CloudFormation, and EventBridge.

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "ResourceInventoryRead",
      "Effect": "Allow",
      "Action": [
        "ec2:Describe*",
        "iam:ListRoles",
        "iam:ListUsers",
        "iam:GetRole",
        "iam:GetUser",
        "s3:ListAllMyBuckets",
        "s3:GetBucketLocation",
        "elasticfilesystem:DescribeFileSystems",
        "route53:ListHostedZones",
        "elasticloadbalancing:Describe*",
        "autoscaling:Describe*",
        "cloudwatch:DescribeAlarms",
        "logs:DescribeLogGroups",
        "cloudtrail:DescribeTrails",
        "config:DescribeConfigurationRecorders",
        "config:DescribeConfigRules",
        "lambda:ListFunctions",
        "lambda:GetFunction",
        "ecs:ListClusters",
        "ecs:DescribeClusters",
        "ecs:ListServices",
        "ecs:DescribeServices",
        "eks:ListClusters",
        "eks:DescribeCluster",
        "ecr:DescribeRepositories",
        "rds:DescribeDBInstances",
        "dynamodb:ListTables",
        "dynamodb:DescribeTable",
        "kms:ListKeys",
        "kms:DescribeKey",
        "secretsmanager:ListSecrets",
        "ssm:DescribeParameters",
        "guardduty:ListDetectors",
        "guardduty:GetDetector",
        "securityhub:DescribeHub",
        "wafv2:ListWebACLs",
        "shield:ListProtections",
        "codepipeline:ListPipelines",
        "codebuild:ListProjects",
        "codebuild:BatchGetProjects",
        "cloudformation:ListStacks",
        "cloudformation:DescribeStacks",
        "events:ListEventBuses",
        "events:ListRules",
        "tag:GetResources"
      ],
      "Resource": "*"
    }
  ]
}
```

**Note:** Some APIs return empty results if the service is not enabled in an account/region (e.g. GuardDuty, Security Hub, Shield Advanced). The scanner continues across all services.

### What NOT to grant

- No `*` write actions (`Create*`, `Delete*`, `Modify*`, `Put*`) on the read role  
- No `iam:*` except optionally `iam:GetRole` for role metadata  
- No `sts:AssumeRole` on the member account read role (only on the scanner principal)  

Fix commands in reports are **suggestions** — execute them with a separate elevated role after human review.

---

## 13. Security best practices

| Practice | Detail |
|----------|--------|
| **Use ExternalId** | On every `sts:AssumeRole` trust relationship |
| **No static keys on servers** | EC2 instance profile or ECS task role for scanner |
| **SCPs** | Deny destructive actions from scanner roles at org level |
| **Separate roles** | Read role for scanning vs change role for remediation |
| **Audit logging** | CloudTrail in all accounts; alert on unusual `AssumeRole` |
| **Rotate ExternalId** | Quarterly or on personnel changes |
| **Network isolation** | Backend in private subnet; egress only to AWS APIs and OpenAI |
| **Review fix commands** | Treat AI-generated CLI commands as proposals, not auto-executed |

---

## 14. Operational runbook

### Adding a new AWS account

1. Invite account to AWS Organizations.  
2. Deploy `CostDetectiveReadRole` via StackSet.  
3. Add CLI profile to `~/.aws/config`.  
4. Create resource groups in the new account.  
5. Update account registry JSON.  
6. Verify `aws group list` includes new groups.  
7. Run test analysis from Dashboard.  

### Removing an account

1. Remove profile from config and registry.  
2. Revoke trust policy or delete `CostDetectiveReadRole`.  
3. Remove account from Organizations (after resource cleanup).  

### Scheduled analysis (optional)

Use cron + API script to POST `/api/analyze` per group nightly:

```bash
# Requires service account JWT
curl -X POST http://localhost:8000/api/analyze \
  -H "Authorization: Bearer $SERVICE_TOKEN" \
  -H "Content-Type: application/json" \
  -d "{\"resource_group\": \"prod-payments-123456789012-us-east-1\", \"analysis_id\": \"$(uuidgen)\"}"
```

---

## 15. Troubleshooting

| Symptom | Cause | Resolution |
|---------|-------|------------|
| Empty resource group dropdown | Aggregator not merging profiles | Test `aws group list` per profile |
| `AccessDenied` on AssumeRole | Wrong trust policy or ExternalId | Verify trust policy account ID and ExternalId |
| Groups from only one account | Wrapper not iterating all profiles | Fix aggregator script |
| `Invalid resource group` | Group exists in wrong account | Match group name to profile resolver |
| Zero resources in group | Missing tags on resources | Apply tag policy; update group filters |
| AI suggests wrong instance type | Stale inventory | Re-run scan; verify CloudWatch metrics access |
| Slow analysis | Large group + many accounts | Split groups by region; run off-peak |

---

## 16. Future enhancements

Planned improvements for native multi-account support in the application:

| Enhancement | Benefit |
|-------------|---------|
| `aws_accounts` DB table | Store account metadata in PostgreSQL |
| Profile resolver in `aws_scanner.py` | Native `--profile` per resource group |
| Account filter on Dashboard | UI filter by account before group selection |
| Cost Explorer API integration | Validate AI savings with real billing data |
| AWS SSO (IAM Identity Center) | User federation instead of local JWT only |

---

## Quick reference

```bash
# Verify role assumption
aws sts assume-role \
  --role-arn arn:aws:iam::123456789012:role/CostDetectiveReadRole \
  --role-session-name cost-detective-test \
  --external-id cost-detective-EXTERNAL_ID \
  --profile cost-detective-scanner

# List groups for one account
aws group list --profile prod-payments

# Scan one group
aws resource list --resource-group prod-payments-123456789012-us-east-1 -o json --profile prod-payments
```

For application setup, see [README.md](../README.md).  
For system design, see [Architecture.md](../Architecture.md).  
For request lifecycle, see [RequestFlow.md](../RequestFlow.md).
