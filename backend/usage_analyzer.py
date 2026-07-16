"""Detect unused and idle AWS resources for delete recommendations."""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from typing import Any

import boto3
from botocore.exceptions import ClientError

IDLE_DAYS_THRESHOLD = int(os.getenv("AWS_IDLE_DAYS_THRESHOLD", "30"))


def _session() -> boto3.Session:
    profile = os.getenv("AWS_PROFILE")
    region = os.getenv("AWS_DEFAULT_REGION", "us-east-1")
    if profile:
        return boto3.Session(profile_name=profile, region_name=region)
    return boto3.Session(region_name=region)


def _client(service: str, session: boto3.Session, region: str):
    return session.client(service, region_name=region)


def _days_since(value: datetime | None) -> int | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    delta = datetime.now(timezone.utc) - value
    return max(delta.days, 0)


def _mark_resource(
    resource: dict[str, Any],
    *,
    usage_status: str,
    idle_days: int | None,
    delete_recommended: bool,
    usage_reason: str,
) -> dict[str, Any]:
    updated = dict(resource)
    updated["usage_status"] = usage_status
    updated["idle_days"] = idle_days
    updated["delete_recommended"] = delete_recommended
    updated["usage_reason"] = usage_reason
    return updated


def _heuristic_usage(resource: dict[str, Any]) -> dict[str, Any]:
    service = resource.get("service", "")
    status = str(resource.get("status", "")).lower()
    name = resource.get("name", "")
    resource_type = resource.get("type", "")

    if service == "EC2" and status in {"stopped", "stopping"}:
        return _mark_resource(
            resource,
            usage_status="stopped",
            idle_days=IDLE_DAYS_THRESHOLD,
            delete_recommended=True,
            usage_reason=f"EC2 instance is stopped. Consider terminating if unused for {IDLE_DAYS_THRESHOLD}+ days.",
        )

    if service == "EBS" and status == "available":
        return _mark_resource(
            resource,
            usage_status="unused",
            idle_days=IDLE_DAYS_THRESHOLD,
            delete_recommended=True,
            usage_reason="EBS volume is unattached and still incurring storage charges.",
        )

    if service == "RDS" and status in {"stopped", "stopping"}:
        return _mark_resource(
            resource,
            usage_status="stopped",
            idle_days=IDLE_DAYS_THRESHOLD,
            delete_recommended=True,
            usage_reason="RDS instance is stopped. Delete if no longer required.",
        )

    if service in {"ECS", "Fargate"} and resource_type.endswith(":service"):
        sku = str(resource.get("sku", ""))
        if "desired=0" in sku or "tasks=0" in sku:
            return _mark_resource(
                resource,
                usage_status="unused",
                idle_days=IDLE_DAYS_THRESHOLD,
                delete_recommended=True,
                usage_reason="ECS/Fargate service has zero running tasks.",
            )

    if service == "CloudWatch" and resource_type.endswith(":log-group"):
        sku = str(resource.get("sku", ""))
        if "retention=never" in sku or "retention=None" in sku:
            return _mark_resource(
                resource,
                usage_status="idle",
                idle_days=None,
                delete_recommended=False,
                usage_reason="Log group has no retention policy and may accumulate storage costs.",
            )

    return _mark_resource(
        resource,
        usage_status="active",
        idle_days=None,
        delete_recommended=False,
        usage_reason="No idle/unused signal from inventory metadata.",
    )


def _check_lambda_invocations(
    resource: dict[str, Any],
    session: boto3.Session,
    region: str,
) -> dict[str, Any]:
    if resource.get("service") != "Lambda":
        return resource

    cw = _client("cloudwatch", session, region)
    function_name = resource.get("name", "")
    if not function_name:
        return resource

    try:
        response = cw.get_metric_statistics(
            Namespace="AWS/Lambda",
            MetricName="Invocations",
            Dimensions=[{"Name": "FunctionName", "Value": function_name}],
            StartTime=datetime.now(timezone.utc) - timedelta(days=IDLE_DAYS_THRESHOLD),
            EndTime=datetime.now(timezone.utc),
            Period=IDLE_DAYS_THRESHOLD * 86400,
            Statistics=["Sum"],
        )
        total = sum(point.get("Sum", 0) for point in response.get("Datapoints", []))
        if total == 0:
            return _mark_resource(
                resource,
                usage_status="unused",
                idle_days=IDLE_DAYS_THRESHOLD,
                delete_recommended=True,
                usage_reason=(
                    f"Lambda function had zero invocations in the last {IDLE_DAYS_THRESHOLD} days."
                ),
            )
    except ClientError:
        pass

    return resource


def _check_ec2_cpu(
    resource: dict[str, Any],
    session: boto3.Session,
    region: str,
) -> dict[str, Any]:
    if resource.get("service") != "EC2" or resource.get("usage_status") == "stopped":
        return resource

    instance_id = resource.get("arn", "").split("/")[-1] or resource.get("name", "")
    if not instance_id.startswith("i-"):
        return resource

    cw = _client("cloudwatch", session, region)
    try:
        response = cw.get_metric_statistics(
            Namespace="AWS/EC2",
            MetricName="CPUUtilization",
            Dimensions=[{"Name": "InstanceId", "Value": instance_id}],
            StartTime=datetime.now(timezone.utc) - timedelta(days=IDLE_DAYS_THRESHOLD),
            EndTime=datetime.now(timezone.utc),
            Period=IDLE_DAYS_THRESHOLD * 86400,
            Statistics=["Maximum"],
        )
        if not response.get("Datapoints"):
            return resource
        max_cpu = max(point.get("Maximum", 0) for point in response["Datapoints"])
        if max_cpu < 1.0:
            return _mark_resource(
                resource,
                usage_status="idle",
                idle_days=IDLE_DAYS_THRESHOLD,
                delete_recommended=True,
                usage_reason=(
                    f"EC2 instance CPU stayed below 1% for {IDLE_DAYS_THRESHOLD} days. Likely unused."
                ),
            )
    except ClientError:
        pass

    return resource


def _scan_unassociated_eips(regions: list[str], session: boto3.Session) -> list[dict[str, Any]]:
    resources: list[dict[str, Any]] = []
    for region in regions:
        ec2 = _client("ec2", session, region)
        try:
            for address in ec2.describe_addresses().get("Addresses", []):
                if address.get("AssociationId"):
                    continue
                alloc_id = address.get("AllocationId", address.get("PublicIp", ""))
                resources.append(
                    {
                        "type": "ec2:elastic-ip",
                        "service": "EC2",
                        "name": alloc_id,
                        "location": region,
                        "sku": "unassociated-eip",
                        "tags": {},
                        "arn": "",
                        "status": "unused",
                        "usage_status": "unused",
                        "idle_days": IDLE_DAYS_THRESHOLD,
                        "delete_recommended": True,
                        "usage_reason": "Elastic IP is not associated with any instance.",
                    }
                )
        except ClientError:
            continue
    return resources


def enrich_resources_with_usage(
    resources: list[dict[str, Any]],
    regions: list[str],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Return enriched resources and a list of unused delete candidates."""
    session = _session()
    enriched: list[dict[str, Any]] = []

    for resource in resources:
        item = _heuristic_usage(resource)
        region = item.get("location", regions[0] if regions else "us-east-1")
        if region == "global":
            region = regions[0] if regions else "us-east-1"
        item = _check_lambda_invocations(item, session, region)
        item = _check_ec2_cpu(item, session, region)
        enriched.append(item)

    enriched.extend(_scan_unassociated_eips(regions, session))

    unused_candidates = [
        {
            "service": item.get("service"),
            "resource_name": item.get("name"),
            "resource_type": item.get("type"),
            "location": item.get("location"),
            "idle_days": item.get("idle_days"),
            "usage_status": item.get("usage_status"),
            "usage_reason": item.get("usage_reason"),
            "delete_recommended": item.get("delete_recommended", False),
            "suggested_action": "delete" if item.get("delete_recommended") else "review",
        }
        for item in enriched
        if item.get("delete_recommended") or item.get("usage_status") in {"unused", "stopped", "idle"}
    ]

    return enriched, unused_candidates
