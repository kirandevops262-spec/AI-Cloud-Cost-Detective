"""AWS CLI integration for listing resource groups and scanning resources."""

from __future__ import annotations

import json
import shutil
import subprocess
from typing import Any


class AWSScannerError(Exception):
    """Base error for AWS scanner failures."""


class AWSCLINotInstalledError(AWSScannerError):
    """Raised when the AWS CLI binary is not available on PATH."""


class AWSNotAuthenticatedError(AWSScannerError):
    """Raised when AWS CLI is installed but credentials are missing or invalid."""


class InvalidResourceGroupError(AWSScannerError):
    """Raised when the requested resource group does not exist."""


def _run_aws_cli(args: list[str]) -> Any:
    """Run an AWS CLI command and return parsed JSON output."""
    if shutil.which("aws") is None:
        raise AWSCLINotInstalledError(
            "AWS CLI is not installed. Install it from https://aws.amazon.com/cli/"
        )

    try:
        result = subprocess.run(
            ["aws", *args],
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
    return {
        "type": raw.get("type") or raw.get("resourceType") or raw.get("resource_type") or "",
        "name": raw.get("name") or raw.get("resourceName") or raw.get("resource_name") or "",
        "location": raw.get("location")
        or raw.get("region")
        or raw.get("availabilityZone")
        or raw.get("availability_zone")
        or "",
        "sku": raw.get("sku") or raw.get("instanceType") or raw.get("instance_type") or "",
        "tags": _normalize_tags(raw.get("tags")),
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
    payload = _run_aws_cli(["group", "list"])
    return _extract_group_names(payload)


def analyze_resource_group(resource_group: str) -> dict[str, Any]:
    """Fetch and normalize all resources in a resource group."""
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

    return {
        "resource_group": resource_group,
        "resources": resources,
        "resource_count": len(resources),
    }
