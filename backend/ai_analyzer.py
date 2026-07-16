"""OpenAI-powered cost analysis for AWS resources."""

from __future__ import annotations

import json
import os
from typing import Any

from openai import OpenAI

ANALYSIS_MODEL = "gpt-4o"

SYSTEM_PROMPT = """You are an AWS cost optimization expert. Analyze the provided AWS resources
and identify over-provisioning, unused or idle resources, misconfigurations, wrong pricing tiers,
and other cost optimization opportunities.

The scanner detects these AWS services: EC2, VPC, IAM, S3, EBS, EFS, Route 53, ALB/NLB,
Auto Scaling, CloudWatch, CloudTrail, AWS Config, Lambda, ECS, EKS, Fargate, ECR, RDS,
DynamoDB, KMS, Secrets Manager, Systems Manager (SSM), GuardDuty, Security Hub, WAF, Shield,
CodePipeline, CodeBuild, CloudFormation, and EventBridge.

Focus cost recommendations on billable/usage-driven resources (compute, storage, networking,
databases, containers, serverless). Security and governance services (IAM, GuardDuty, WAF,
Security Hub, KMS) should be reviewed for unused or duplicate configurations, not removal
without security review.

Respond with valid JSON only, using this exact schema:
{
  "summary": "Brief overall assessment of cost health and top findings",
  "issues": [
    {
      "title": "Short issue title",
      "description": "What is wrong and why it costs money",
      "severity": "high|medium|low",
      "issue_type": "over-provisioned|unused|misconfigured",
      "resource_name": "Affected resource name",
      "resource_type": "Affected resource type",
      "estimated_monthly_savings": 0.0,
      "fix_command": "aws <service> <action> ..."
    }
  ],
  "estimated_savings": {
    "monthly": 0.0,
    "annual": 0.0,
    "currency": "USD"
  },
  "fix_commands": [
    {
      "description": "What this command does",
      "command": "aws <service> <action> ..."
    }
  ]
}

Rules:
- severity must be exactly "high", "medium", or "low"
- issue_type must be exactly "over-provisioned", "unused", or "misconfigured"
- each issue must include a runnable fix_command AWS CLI command
- estimated savings must be numeric (USD)
- fix_commands must contain runnable AWS CLI commands
- if no issues are found, return an empty issues array and explain in summary
"""


class AIAnalyzerError(Exception):
    """Base error for AI analysis failures."""


class OpenAIKeyMissingError(AIAnalyzerError):
    """Raised when OPENAI_API_KEY is not configured."""


def _get_client() -> OpenAI:
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise OpenAIKeyMissingError(
            "OPENAI_API_KEY is not set. Copy .env.example to .env and add your API key."
        )
    return OpenAI(api_key=api_key)


def _build_user_prompt(scan_result: dict[str, Any]) -> str:
    resource_group = scan_result.get("resource_group", "unknown")
    resources = scan_result.get("resources", [])
    resource_count = scan_result.get("resource_count", len(resources))

    return (
        f"Analyze the following AWS resource group for cost optimization opportunities.\n\n"
        f"Resource group: {resource_group}\n"
        f"Resource count: {resource_count}\n\n"
        f"Resources JSON:\n{json.dumps(resources, indent=2)}"
    )


def _normalize_issue(raw: dict[str, Any]) -> dict[str, Any]:
    severity = str(raw.get("severity", "medium")).lower()
    if severity not in {"high", "medium", "low"}:
        severity = "medium"

    issue_type = str(raw.get("issue_type", "misconfigured")).lower().replace("_", "-")
    if issue_type not in {"over-provisioned", "unused", "misconfigured"}:
        lowered = f"{raw.get('title', '')} {raw.get('description', '')}".lower()
        if "over-provision" in lowered or "oversized" in lowered:
            issue_type = "over-provisioned"
        elif "unused" in lowered or "idle" in lowered:
            issue_type = "unused"
        else:
            issue_type = "misconfigured"

    savings = raw.get("estimated_monthly_savings", 0)
    try:
        estimated_monthly_savings = float(savings)
    except (TypeError, ValueError):
        estimated_monthly_savings = 0.0

    fix_command = str(raw.get("fix_command", ""))
    if not fix_command and isinstance(raw.get("fix_commands"), list) and raw["fix_commands"]:
        first = raw["fix_commands"][0]
        if isinstance(first, dict):
            fix_command = str(first.get("command", ""))

    return {
        "title": str(raw.get("title", "")),
        "description": str(raw.get("description", "")),
        "severity": severity,
        "issue_type": issue_type,
        "resource_name": str(raw.get("resource_name", "")),
        "resource_type": str(raw.get("resource_type", "")),
        "estimated_monthly_savings": estimated_monthly_savings,
        "fix_command": fix_command,
    }


def _normalize_savings(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        return {"monthly": 0.0, "annual": 0.0, "currency": "USD"}

    try:
        monthly = float(raw.get("monthly", 0))
    except (TypeError, ValueError):
        monthly = 0.0

    try:
        annual = float(raw.get("annual", monthly * 12))
    except (TypeError, ValueError):
        annual = monthly * 12

    return {
        "monthly": monthly,
        "annual": annual,
        "currency": str(raw.get("currency", "USD")),
    }


def _normalize_fix_commands(raw: Any) -> list[dict[str, str]]:
    if not isinstance(raw, list):
        return []

    commands: list[dict[str, str]] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        command = item.get("command")
        if not command:
            continue
        commands.append(
            {
                "description": str(item.get("description", "")),
                "command": str(command),
            }
        )
    return commands


def _parse_analysis(content: str) -> dict[str, Any]:
    try:
        payload = json.loads(content)
    except json.JSONDecodeError as exc:
        raise AIAnalyzerError(f"Failed to parse AI response as JSON: {exc}") from exc

    if not isinstance(payload, dict):
        raise AIAnalyzerError("AI response was not a JSON object.")

    issues_raw = payload.get("issues", [])
    issues = [_normalize_issue(item) for item in issues_raw if isinstance(item, dict)]

    return {
        "summary": str(payload.get("summary", "")),
        "issues": issues,
        "estimated_savings": _normalize_savings(payload.get("estimated_savings")),
        "fix_commands": _normalize_fix_commands(payload.get("fix_commands")),
    }


def analyze_costs(scan_result: dict[str, Any]) -> dict[str, Any]:
    """Run AI cost analysis on AWS scanner results."""
    client = _get_client()

    try:
        response = client.chat.completions.create(
            model=ANALYSIS_MODEL,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": _build_user_prompt(scan_result)},
            ],
            temperature=0.2,
        )
    except Exception as exc:
        raise AIAnalyzerError(f"OpenAI API request failed: {exc}") from exc

    content = response.choices[0].message.content
    if not content:
        raise AIAnalyzerError("OpenAI API returned an empty response.")

    analysis = _parse_analysis(content)
    return {
        "resource_group": scan_result.get("resource_group"),
        "resource_count": scan_result.get("resource_count", 0),
        "resources": scan_result.get("resources", []),
        "analysis": analysis,
    }
