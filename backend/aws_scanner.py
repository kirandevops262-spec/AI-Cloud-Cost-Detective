"""AWS resource discovery for cost optimization analysis."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from typing import Any

from aws_service_scanner import (
    SUPPORTED_AWS_SERVICES,
    AWSBotoNotAuthenticatedError,
    discover_resource_groups,
    filter_resources_by_group,
    scan_all_services,
)
from usage_analyzer import enrich_resources_with_usage


class AWSScannerError(Exception):
    """Base error for AWS scanner failures."""


class AWSCLINotInstalledError(AWSScannerError):
    """Raised when the AWS CLI binary is not available on PATH."""


class AWSNotAuthenticatedError(AWSScannerError):
    """Raised when AWS CLI is installed but credentials are missing or invalid."""


class InvalidResourceGroupError(AWSScannerError):
    """Raised when the requested resource group does not exist."""


def _use_cli_scanner() -> bool:
    return os.getenv("AWS_SCANNER_MODE", "boto3").lower() == "cli"


def _run_aws_cli(args: list[str]) -> Any:
    """Run an AWS CLI command and return parsed JSON output."""
    if shutil.which("aws") is None:
        raise AWSCLINotInstalledError(
            "AWS CLI is not installed. Install it from https://aws.amazon.com/cli/"
        )

    cmd = ["aws", *args]
    profile = os.getenv("AWS_PROFILE")
    if profile:
        cmd.extend(["--profile", profile])

    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError as exc:
        raise AWSCLINotInstalledError(
            "AWS CLI is not installed. Install it from https://aws.amazon.com/cli/"
        ) from exc

    if result.returncode != 0:
        stderr = (result.stderr or "").strip()
        stdout = (result.stdout or "").strip()
        message = stderr or stdout or "AWS CLI command failed"

        if _is_auth_error(message):
            raise AWSNotAuthenticatedError(
                "AWS CLI is not authenticated. Run `aws configure` or set valid credentials."
            )

        raise AWSScannerError(message)

    output = (result.stdout or "").strip()
    if not output:
        return {}

    try:
        return json.loads(output)
    except json.JSONDecodeError as exc:
        raise AWSScannerError(f"Failed to parse AWS CLI JSON output: {exc}") from exc


def _is_auth_error(message: str) -> bool:
    lowered = message.lower()
    auth_markers = (
        "unable to locate credentials",
        "expired token",
        "invalid security token",
        "not authorized",
        "access denied",
        "unrecognizedclientexception",
        "authfailure",
        "sso",
        "login",
        "no credentials",
    )
    return any(marker in lowered for marker in auth_markers)


def _extract_group_names(payload: Any) -> list[str]:
    if isinstance(payload, list):
        groups: list[str] = []
        for item in payload:
            if isinstance(item, str):
                groups.append(item)
            elif isinstance(item, dict):
                name = item.get("name") or item.get("resourceGroup") or item.get("group")
                if isinstance(name, str):
                    groups.append(name)
        return groups

    if isinstance(payload, dict):
        for key in ("groups", "resourceGroups", "resource_groups", "items"):
            value = payload.get(key)
            if value is not None:
                return _extract_group_names(value)

    return []


def _normalize_tags(raw_tags: Any) -> dict[str, str]:
    if isinstance(raw_tags, dict):
        return {str(key): str(value) for key, value in raw_tags.items()}

    if isinstance(raw_tags, list):
        tags: dict[str, str] = {}
        for item in raw_tags:
            if not isinstance(item, dict):
                continue
            key = item.get("Key") or item.get("key")
            value = item.get("Value") or item.get("value")
            if key is not None and value is not None:
                tags[str(key)] = str(value)
        return tags

    return {}


def _normalize_resource(raw: dict[str, Any]) -> dict[str, Any]:
    service = raw.get("service") or ""
    resource_type = raw.get("type") or raw.get("resourceType") or raw.get("resource_type") or ""
    if service and ":" not in str(resource_type):
        resource_type = f"{service.lower()}:{resource_type.split(':')[-1]}"

    return {
        "type": resource_type,
        "service": service or resource_type.split(":")[0].upper(),
        "name": raw.get("name") or raw.get("resourceName") or raw.get("resource_name") or "",
        "location": raw.get("location")
        or raw.get("region")
        or raw.get("availabilityZone")
        or raw.get("availability_zone")
        or "",
        "sku": raw.get("sku") or raw.get("instanceType") or raw.get("instance_type") or "",
        "tags": _normalize_tags(raw.get("tags")),
        "arn": raw.get("arn", ""),
        "status": raw.get("status", ""),
        "usage_status": raw.get("usage_status", "active"),
        "idle_days": raw.get("idle_days"),
        "delete_recommended": raw.get("delete_recommended", False),
        "usage_reason": raw.get("usage_reason", ""),
    }


def _extract_resources(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        resources = payload
    elif isinstance(payload, dict):
        resources = None
        for key in ("resources", "items", "data"):
            value = payload.get(key)
            if isinstance(value, list):
                resources = value
                break
        resources = resources or []
    else:
        resources = []

    normalized: list[dict[str, Any]] = []
    for item in resources:
        if isinstance(item, dict):
            normalized.append(_normalize_resource(item))
    return normalized


def list_resource_groups() -> list[str]:
    """Return all AWS resource group names."""
    if _use_cli_scanner():
        payload = _run_aws_cli(["group", "list"])
        groups = _extract_group_names(payload)
        return groups or ["all-services"]

    try:
        return discover_resource_groups()
    except AWSBotoNotAuthenticatedError as exc:
        raise AWSNotAuthenticatedError(str(exc)) from exc
    except Exception as exc:
        raise AWSScannerError(f"Failed to list resource groups: {exc}") from exc


def analyze_resource_group(resource_group: str) -> dict[str, Any]:
    """Fetch and normalize all resources in a resource group."""
    if _use_cli_scanner():
        return _analyze_via_cli(resource_group)

    try:
        scan_result = scan_all_services()
        resources = filter_resources_by_group(scan_result["resources"], resource_group)

        if resource_group != "all-services" and not resources:
            raise InvalidResourceGroupError(
                f"Resource group '{resource_group}' was not found or has no matching resources."
            )

        regions = scan_result.get("regions_scanned", [])
        enriched, unused_candidates = enrich_resources_with_usage(resources, regions)
        normalized = [_normalize_resource(item) for item in enriched]
        services_found = sorted({item["service"] for item in normalized if item.get("service")})

        return {
            "resource_group": resource_group,
            "resources": normalized,
            "resource_count": len(normalized),
            "services_detected": services_found,
            "supported_services": SUPPORTED_AWS_SERVICES,
            "regions_scanned": regions,
            "scan_errors": scan_result.get("scan_errors", []),
            "unused_candidates": unused_candidates,
            "unused_count": len(unused_candidates),
        }
    except AWSBotoNotAuthenticatedError as exc:
        raise AWSNotAuthenticatedError(str(exc)) from exc
    except InvalidResourceGroupError:
        raise
    except Exception as exc:
        raise AWSScannerError(f"Failed to scan AWS resources: {exc}") from exc


def _analyze_via_cli(resource_group: str) -> dict[str, Any]:
    try:
        payload = _run_aws_cli(
            ["resource", "list", "--resource-group", resource_group, "-o", "json"]
        )
    except AWSScannerError as exc:
        message = str(exc).lower()
        if "resource group" in message and (
            "not found" in message or "does not exist" in message or "invalid" in message
        ):
            raise InvalidResourceGroupError(
                f"Resource group '{resource_group}' was not found."
            ) from exc
        raise

    resources = _extract_resources(payload)

    if not resources and isinstance(payload, dict):
        error = payload.get("error") or payload.get("message")
        if isinstance(error, str):
            lowered = error.lower()
            if "not found" in lowered or "does not exist" in lowered or "invalid" in lowered:
                raise InvalidResourceGroupError(
                    f"Resource group '{resource_group}' was not found."
                )

    services_found = sorted({item["service"] for item in resources if item.get("service")})

    return {
        "resource_group": resource_group,
        "resources": resources,
        "resource_count": len(resources),
        "services_detected": services_found,
        "supported_services": SUPPORTED_AWS_SERVICES,
    }
