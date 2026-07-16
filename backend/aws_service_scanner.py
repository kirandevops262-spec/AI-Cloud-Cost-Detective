"""Boto3-based discovery for AWS services relevant to cost optimization."""

from __future__ import annotations

import os
from typing import Any, Callable

import boto3
from botocore.exceptions import (
    BotoCoreError,
    ClientError,
    NoCredentialsError,
    PartialCredentialsError,
)

# All AWS service categories this agent detects
SUPPORTED_AWS_SERVICES: list[str] = [
    "EC2",
    "VPC",
    "IAM",
    "S3",
    "EBS",
    "EFS",
    "Route53",
    "ALB/NLB",
    "AutoScaling",
    "CloudWatch",
    "CloudTrail",
    "Config",
    "Lambda",
    "ECS",
    "EKS",
    "Fargate",
    "ECR",
    "RDS",
    "DynamoDB",
    "KMS",
    "SecretsManager",
    "SSM",
    "GuardDuty",
    "SecurityHub",
    "WAF",
    "Shield",
    "CodePipeline",
    "CodeBuild",
    "CloudFormation",
    "EventBridge",
]


class AWSServiceScannerError(Exception):
    """Base error for boto3 service scanning."""


class AWSBotoNotAuthenticatedError(AWSServiceScannerError):
    """Raised when boto3 cannot locate valid credentials."""


def _is_auth_error(exc: Exception) -> bool:
    if isinstance(exc, (NoCredentialsError, PartialCredentialsError)):
        return True
    if isinstance(exc, ClientError):
        code = exc.response.get("Error", {}).get("Code", "")
        return code in {
            "ExpiredToken",
            "ExpiredTokenException",
            "InvalidClientTokenId",
            "UnrecognizedClientException",
            "AccessDenied",
            "AuthFailure",
        }
    message = str(exc).lower()
    return any(
        marker in message
        for marker in ("unable to locate credentials", "expired token", "not authorized")
    )


def _session() -> boto3.Session:
    profile = os.getenv("AWS_PROFILE")
    region = os.getenv("AWS_DEFAULT_REGION", "us-east-1")
    if profile:
        return boto3.Session(profile_name=profile, region_name=region)
    return boto3.Session(region_name=region)


def _client(service: str, session: boto3.Session, region: str):
    return session.client(service, region_name=region)


def _tags_list_to_dict(tags: list[dict[str, str]] | None) -> dict[str, str]:
    if not tags:
        return {}
    return {item.get("Key", ""): item.get("Value", "") for item in tags if item.get("Key")}


def _resource(
    *,
    service: str,
    resource_type: str,
    name: str,
    location: str,
    sku: str = "",
    tags: dict[str, str] | None = None,
    arn: str = "",
    status: str = "",
) -> dict[str, Any]:
    return {
        "type": f"{service.lower()}:{resource_type}",
        "service": service,
        "name": name,
        "location": location,
        "sku": sku,
        "tags": tags or {},
        "arn": arn,
        "status": status,
    }


def get_scan_regions(session: boto3.Session) -> list[str]:
    if os.getenv("AWS_SCAN_ALL_REGIONS", "").lower() in ("1", "true", "yes"):
        ec2 = _client("ec2", session, "us-east-1")
        response = ec2.describe_regions(AllRegions=False)
        return sorted(region["RegionName"] for region in response.get("Regions", []))

    configured = os.getenv("AWS_SCAN_REGIONS", "")
    if configured:
        return [region.strip() for region in configured.split(",") if region.strip()]

    return [session.region_name or os.getenv("AWS_DEFAULT_REGION", "us-east-1")]


def _safe_scan(
    service_name: str,
    scan_fn: Callable[[], list[dict[str, Any]]],
    errors: list[str],
) -> list[dict[str, Any]]:
    try:
        return scan_fn()
    except Exception as exc:
        if _is_auth_error(exc):
            raise AWSBotoNotAuthenticatedError(
                "AWS credentials are missing or invalid. Run `aws configure` or set a profile."
            ) from exc
        errors.append(f"{service_name}: {exc}")
        return []


def _scan_ec2(region: str, session: boto3.Session) -> list[dict[str, Any]]:
    ec2 = _client("ec2", session, region)
    resources: list[dict[str, Any]] = []

    for reservation in ec2.describe_instances().get("Reservations", []):
        for instance in reservation.get("Instances", []):
            name = instance.get("InstanceId", "")
            tags = _tags_list_to_dict(instance.get("Tags"))
            resources.append(
                _resource(
                    service="EC2",
                    resource_type="instance",
                    name=tags.get("Name", name),
                    location=region,
                    sku=instance.get("InstanceType", ""),
                    tags=tags,
                    arn=instance.get("InstanceArn", ""),
                    status=instance.get("State", {}).get("Name", ""),
                )
            )
    return resources


def _scan_vpc(region: str, session: boto3.Session) -> list[dict[str, Any]]:
    ec2 = _client("ec2", session, region)
    resources: list[dict[str, Any]] = []

    for vpc in ec2.describe_vpcs().get("Vpcs", []):
        tags = _tags_list_to_dict(vpc.get("Tags"))
        resources.append(
            _resource(
                service="VPC",
                resource_type="vpc",
                name=tags.get("Name", vpc.get("VpcId", "")),
                location=region,
                sku=vpc.get("CidrBlock", ""),
                tags=tags,
                status=vpc.get("State", ""),
            )
        )

    for subnet in ec2.describe_subnets().get("Subnets", []):
        tags = _tags_list_to_dict(subnet.get("Tags"))
        resources.append(
            _resource(
                service="VPC",
                resource_type="subnet",
                name=tags.get("Name", subnet.get("SubnetId", "")),
                location=region,
                sku=subnet.get("CidrBlock", ""),
                tags=tags,
            )
        )

    for nat in ec2.describe_nat_gateways().get("NatGateways", []):
        tags = _tags_list_to_dict(nat.get("Tags"))
        resources.append(
            _resource(
                service="VPC",
                resource_type="nat-gateway",
                name=tags.get("Name", nat.get("NatGatewayId", "")),
                location=region,
                tags=tags,
                status=nat.get("State", ""),
            )
        )
    return resources


def _scan_iam(session: boto3.Session) -> list[dict[str, Any]]:
    iam = _client("iam", session, "us-east-1")
    resources: list[dict[str, Any]] = []

    for role in iam.list_roles().get("Roles", []):
        resources.append(
            _resource(
                service="IAM",
                resource_type="role",
                name=role.get("RoleName", ""),
                location="global",
                arn=role.get("Arn", ""),
            )
        )

    for user in iam.list_users().get("Users", []):
        resources.append(
            _resource(
                service="IAM",
                resource_type="user",
                name=user.get("UserName", ""),
                location="global",
                arn=user.get("Arn", ""),
            )
        )
    return resources


def _scan_s3(session: boto3.Session) -> list[dict[str, Any]]:
    s3 = _client("s3", session, "us-east-1")
    resources: list[dict[str, Any]] = []

    for bucket in s3.list_buckets().get("Buckets", []):
        name = bucket.get("Name", "")
        location = "global"
        try:
            loc = s3.get_bucket_location(Bucket=name).get("LocationConstraint") or "us-east-1"
            location = loc
        except ClientError:
            pass
        resources.append(
            _resource(
                service="S3",
                resource_type="bucket",
                name=name,
                location=location,
            )
        )
    return resources


def _scan_ebs(region: str, session: boto3.Session) -> list[dict[str, Any]]:
    ec2 = _client("ec2", session, region)
    resources: list[dict[str, Any]] = []

    for volume in ec2.describe_volumes().get("Volumes", []):
        tags = _tags_list_to_dict(volume.get("Tags"))
        resources.append(
            _resource(
                service="EBS",
                resource_type="volume",
                name=tags.get("Name", volume.get("VolumeId", "")),
                location=region,
                sku=f"{volume.get('VolumeType', '')}:{volume.get('Size', '')}GB",
                tags=tags,
                status=volume.get("State", ""),
            )
        )
    return resources


def _scan_efs(region: str, session: boto3.Session) -> list[dict[str, Any]]:
    efs = _client("efs", session, region)
    resources: list[dict[str, Any]] = []

    for fs in efs.describe_file_systems().get("FileSystems", []):
        tags = _tags_list_to_dict(fs.get("Tags"))
        resources.append(
            _resource(
                service="EFS",
                resource_type="filesystem",
                name=tags.get("Name", fs.get("FileSystemId", "")),
                location=region,
                sku=fs.get("PerformanceMode", ""),
                tags=tags,
                status=fs.get("LifeCycleState", ""),
            )
        )
    return resources


def _scan_route53(session: boto3.Session) -> list[dict[str, Any]]:
    route53 = _client("route53", session, "us-east-1")
    resources: list[dict[str, Any]] = []

    for zone in route53.list_hosted_zones().get("HostedZones", []):
        resources.append(
            _resource(
                service="Route53",
                resource_type="hosted-zone",
                name=zone.get("Name", ""),
                location="global",
                sku=str(zone.get("ResourceRecordSetCount", "")),
            )
        )
    return resources


def _scan_elb(region: str, session: boto3.Session) -> list[dict[str, Any]]:
    elbv2 = _client("elbv2", session, region)
    resources: list[dict[str, Any]] = []

    for lb in elbv2.describe_load_balancers().get("LoadBalancers", []):
        lb_type = lb.get("Type", "application")
        resources.append(
            _resource(
                service="ALB/NLB",
                resource_type=lb_type,
                name=lb.get("LoadBalancerName", ""),
                location=region,
                sku=lb_type,
                arn=lb.get("LoadBalancerArn", ""),
                status=lb.get("State", {}).get("Code", ""),
            )
        )
    return resources


def _scan_autoscaling(region: str, session: boto3.Session) -> list[dict[str, Any]]:
    asg = _client("autoscaling", session, region)
    resources: list[dict[str, Any]] = []

    for group in asg.describe_auto_scaling_groups().get("AutoScalingGroups", []):
        tags = {tag["Key"]: tag["Value"] for tag in group.get("Tags", []) if not tag.get("PropagateAtLaunch")}
        resources.append(
            _resource(
                service="AutoScaling",
                resource_type="auto-scaling-group",
                name=group.get("AutoScalingGroupName", ""),
                location=region,
                sku=f"min={group.get('MinSize')}/max={group.get('MaxSize')}",
                tags=tags,
                arn=group.get("AutoScalingGroupARN", ""),
            )
        )
    return resources


def _scan_cloudwatch(region: str, session: boto3.Session) -> list[dict[str, Any]]:
    cw = _client("cloudwatch", session, region)
    logs = _client("logs", session, region)
    resources: list[dict[str, Any]] = []

    for alarm in cw.describe_alarms().get("MetricAlarms", []):
        resources.append(
            _resource(
                service="CloudWatch",
                resource_type="alarm",
                name=alarm.get("AlarmName", ""),
                location=region,
                sku=alarm.get("Namespace", ""),
            )
        )

    paginator = logs.get_paginator("describe_log_groups")
    for page in paginator.paginate():
        for group in page.get("logGroups", []):
            resources.append(
                _resource(
                    service="CloudWatch",
                    resource_type="log-group",
                    name=group.get("logGroupName", ""),
                    location=region,
                    sku=f"retention={group.get('retentionInDays', 'never')}",
                )
            )
    return resources


def _scan_cloudtrail(region: str, session: boto3.Session) -> list[dict[str, Any]]:
    ct = _client("cloudtrail", session, region)
    resources: list[dict[str, Any]] = []

    for trail in ct.describe_trails(includeShadowTrails=False).get("trailList", []):
        resources.append(
            _resource(
                service="CloudTrail",
                resource_type="trail",
                name=trail.get("Name", ""),
                location=region,
                arn=trail.get("TrailARN", ""),
            )
        )
    return resources


def _scan_config(region: str, session: boto3.Session) -> list[dict[str, Any]]:
    config = _client("config", session, region)
    resources: list[dict[str, Any]] = []

    for recorder in config.describe_configuration_recorders().get("ConfigurationRecorders", []):
        resources.append(
            _resource(
                service="Config",
                resource_type="configuration-recorder",
                name=recorder.get("name", ""),
                location=region,
            )
        )

    for rule in config.describe_config_rules().get("ConfigRules", []):
        resources.append(
            _resource(
                service="Config",
                resource_type="config-rule",
                name=rule.get("ConfigRuleName", ""),
                location=region,
                arn=rule.get("ConfigRuleArn", ""),
            )
        )
    return resources


def _scan_lambda(region: str, session: boto3.Session) -> list[dict[str, Any]]:
    lam = _client("lambda", session, region)
    resources: list[dict[str, Any]] = []

    paginator = lam.get_paginator("list_functions")
    for page in paginator.paginate():
        for fn in page.get("Functions", []):
            resources.append(
                _resource(
                    service="Lambda",
                    resource_type="function",
                    name=fn.get("FunctionName", ""),
                    location=region,
                    sku=f"{fn.get('MemorySize', '')}MB",
                    arn=fn.get("FunctionArn", ""),
                    status=fn.get("State", ""),
                )
            )
    return resources


def _scan_ecs(region: str, session: boto3.Session) -> list[dict[str, Any]]:
    ecs = _client("ecs", session, region)
    resources: list[dict[str, Any]] = []

    cluster_arns = ecs.list_clusters().get("clusterArns", [])
    if not cluster_arns:
        return resources

    for cluster in ecs.describe_clusters(clusters=cluster_arns).get("clusters", []):
        resources.append(
            _resource(
                service="ECS",
                resource_type="cluster",
                name=cluster.get("clusterName", ""),
                location=region,
                sku=f"tasks={cluster.get('runningTasksCount', 0)}",
                arn=cluster.get("clusterArn", ""),
                status=cluster.get("status", ""),
            )
        )

    for arn in cluster_arns:
        service_arns = ecs.list_services(cluster=arn).get("serviceArns", [])
        if not service_arns:
            continue
        for service in ecs.describe_services(cluster=arn, services=service_arns).get("services", []):
            launch_type = service.get("launchType", "EC2")
            service_label = "Fargate" if launch_type == "FARGATE" else "ECS"
            resources.append(
                _resource(
                    service=service_label,
                    resource_type="service",
                    name=service.get("serviceName", ""),
                    location=region,
                    sku=f"{launch_type}:{service.get('desiredCount', 0)}",
                    arn=service.get("serviceArn", ""),
                    status=service.get("status", ""),
                )
            )
    return resources


def _scan_eks(region: str, session: boto3.Session) -> list[dict[str, Any]]:
    eks = _client("eks", session, region)
    resources: list[dict[str, Any]] = []

    for cluster_name in eks.list_clusters().get("clusters", []):
        cluster = eks.describe_cluster(name=cluster_name).get("cluster", {})
        resources.append(
            _resource(
                service="EKS",
                resource_type="cluster",
                name=cluster.get("name", cluster_name),
                location=region,
                sku=cluster.get("version", ""),
                arn=cluster.get("arn", ""),
                status=cluster.get("status", ""),
            )
        )
    return resources


def _scan_ecr(region: str, session: boto3.Session) -> list[dict[str, Any]]:
    ecr = _client("ecr", session, region)
    resources: list[dict[str, Any]] = []

    for repo in ecr.describe_repositories().get("repositories", []):
        resources.append(
            _resource(
                service="ECR",
                resource_type="repository",
                name=repo.get("repositoryName", ""),
                location=region,
                arn=repo.get("repositoryArn", ""),
            )
        )
    return resources


def _scan_rds(region: str, session: boto3.Session) -> list[dict[str, Any]]:
    rds = _client("rds", session, region)
    resources: list[dict[str, Any]] = []

    for instance in rds.describe_db_instances().get("DBInstances", []):
        resources.append(
            _resource(
                service="RDS",
                resource_type="db-instance",
                name=instance.get("DBInstanceIdentifier", ""),
                location=region,
                sku=instance.get("DBInstanceClass", ""),
                arn=instance.get("DBInstanceArn", ""),
                status=instance.get("DBInstanceStatus", ""),
            )
        )
    return resources


def _scan_dynamodb(region: str, session: boto3.Session) -> list[dict[str, Any]]:
    dynamodb = _client("dynamodb", session, region)
    resources: list[dict[str, Any]] = []

    for table_name in dynamodb.list_tables().get("TableNames", []):
        table = dynamodb.describe_table(TableName=table_name).get("Table", {})
        resources.append(
            _resource(
                service="DynamoDB",
                resource_type="table",
                name=table_name,
                location=region,
                sku=table.get("BillingModeSummary", {}).get("BillingMode", ""),
                arn=table.get("TableArn", ""),
                status=table.get("TableStatus", ""),
            )
        )
    return resources


def _scan_kms(region: str, session: boto3.Session) -> list[dict[str, Any]]:
    kms = _client("kms", session, region)
    resources: list[dict[str, Any]] = []

    for key in kms.list_keys().get("Keys", []):
        key_id = key.get("KeyId", "")
        try:
            meta = kms.describe_key(KeyId=key_id).get("KeyMetadata", {})
            resources.append(
                _resource(
                    service="KMS",
                    resource_type="key",
                    name=meta.get("Description") or key_id,
                    location=region,
                    sku=meta.get("KeySpec", ""),
                    arn=meta.get("Arn", ""),
                    status=meta.get("KeyState", ""),
                )
            )
        except ClientError:
            continue
    return resources


def _scan_secrets_manager(region: str, session: boto3.Session) -> list[dict[str, Any]]:
    sm = _client("secretsmanager", session, region)
    resources: list[dict[str, Any]] = []

    for secret in sm.list_secrets().get("SecretList", []):
        resources.append(
            _resource(
                service="SecretsManager",
                resource_type="secret",
                name=secret.get("Name", ""),
                location=region,
                arn=secret.get("ARN", ""),
            )
        )
    return resources


def _scan_ssm(region: str, session: boto3.Session) -> list[dict[str, Any]]:
    ssm = _client("ssm", session, region)
    resources: list[dict[str, Any]] = []

    paginator = ssm.get_paginator("describe_parameters")
    for page in paginator.paginate():
        for param in page.get("Parameters", []):
            resources.append(
                _resource(
                    service="SSM",
                    resource_type="parameter",
                    name=param.get("Name", ""),
                    location=region,
                    sku=param.get("Type", ""),
                )
            )
    return resources


def _scan_guardduty(region: str, session: boto3.Session) -> list[dict[str, Any]]:
    gd = _client("guardduty", session, region)
    resources: list[dict[str, Any]] = []

    for detector_id in gd.list_detectors().get("DetectorIds", []):
        detector = gd.get_detector(DetectorId=detector_id)
        resources.append(
            _resource(
                service="GuardDuty",
                resource_type="detector",
                name=detector_id,
                location=region,
                status=detector.get("Status", ""),
            )
        )
    return resources


def _scan_security_hub(region: str, session: boto3.Session) -> list[dict[str, Any]]:
    sh = _client("securityhub", session, region)
    resources: list[dict[str, Any]] = []

    try:
        hub = sh.describe_hub()
        resources.append(
            _resource(
                service="SecurityHub",
                resource_type="hub",
                name=hub.get("HubArn", "security-hub"),
                location=region,
                arn=hub.get("HubArn", ""),
            )
        )
    except ClientError:
        pass
    return resources


def _scan_waf(region: str, session: boto3.Session) -> list[dict[str, Any]]:
    wafv2 = _client("wafv2", session, region)
    resources: list[dict[str, Any]] = []

    for scope in ("REGIONAL", "CLOUDFRONT"):
        try:
            for acl in wafv2.list_web_acls(Scope=scope).get("WebACLs", []):
                resources.append(
                    _resource(
                        service="WAF",
                        resource_type="web-acl",
                        name=acl.get("Name", ""),
                        location="cloudfront" if scope == "CLOUDFRONT" else region,
                        sku=scope,
                        arn=acl.get("ARN", ""),
                    )
                )
        except ClientError:
            continue
    return resources


def _scan_shield(session: boto3.Session) -> list[dict[str, Any]]:
    shield = _client("shield", session, "us-east-1")
    resources: list[dict[str, Any]] = []

    try:
        for protection in shield.list_protections().get("Protections", []):
            resources.append(
                _resource(
                    service="Shield",
                    resource_type="protection",
                    name=protection.get("Name", ""),
                    location="global",
                    arn=protection.get("ProtectionArn", ""),
                )
            )
    except ClientError:
        pass
    return resources


def _scan_codepipeline(region: str, session: boto3.Session) -> list[dict[str, Any]]:
    cp = _client("codepipeline", session, region)
    resources: list[dict[str, Any]] = []

    for pipeline in cp.list_pipelines().get("pipelines", []):
        resources.append(
            _resource(
                service="CodePipeline",
                resource_type="pipeline",
                name=pipeline.get("name", ""),
                location=region,
                arn=pipeline.get("pipelineArn", "") if "pipelineArn" in pipeline else "",
            )
        )
    return resources


def _scan_codebuild(region: str, session: boto3.Session) -> list[dict[str, Any]]:
    cb = _client("codebuild", session, region)
    resources: list[dict[str, Any]] = []

    for project in cb.list_projects().get("projects", []):
        details = cb.batch_get_projects(names=[project]).get("projects", [])
        if not details:
            continue
        project_detail = details[0]
        resources.append(
            _resource(
                service="CodeBuild",
                resource_type="project",
                name=project_detail.get("name", project),
                location=region,
                sku=project_detail.get("environment", {}).get("computeType", ""),
                arn=project_detail.get("arn", ""),
            )
        )
    return resources


def _scan_cloudformation(region: str, session: boto3.Session) -> list[dict[str, Any]]:
    cfn = _client("cloudformation", session, region)
    resources: list[dict[str, Any]] = []

    paginator = cfn.get_paginator("list_stacks")
    for page in paginator.paginate(StackStatusFilter=["CREATE_COMPLETE", "UPDATE_COMPLETE", "ROLLBACK_COMPLETE"]):
        for stack in page.get("StackSummaries", []):
            resources.append(
                _resource(
                    service="CloudFormation",
                    resource_type="stack",
                    name=stack.get("StackName", ""),
                    location=region,
                    arn=stack.get("StackId", ""),
                    status=stack.get("StackStatus", ""),
                )
            )
    return resources


def _scan_eventbridge(region: str, session: boto3.Session) -> list[dict[str, Any]]:
    events = _client("events", session, region)
    resources: list[dict[str, Any]] = []

    for bus in events.list_event_buses().get("EventBuses", []):
        resources.append(
            _resource(
                service="EventBridge",
                resource_type="event-bus",
                name=bus.get("Name", ""),
                location=region,
                arn=bus.get("Arn", ""),
            )
        )

    for rule in events.list_rules().get("Rules", []):
        resources.append(
            _resource(
                service="EventBridge",
                resource_type="rule",
                name=rule.get("Name", ""),
                location=region,
                sku=rule.get("ScheduleExpression", rule.get("EventPattern", "")),
                arn=rule.get("Arn", ""),
                status=rule.get("State", ""),
            )
        )
    return resources


REGIONAL_SCANNERS: list[tuple[str, Callable[[str, boto3.Session], list[dict[str, Any]]]]] = [
    ("EC2", _scan_ec2),
    ("VPC", _scan_vpc),
    ("EBS", _scan_ebs),
    ("EFS", _scan_efs),
    ("ALB/NLB", _scan_elb),
    ("AutoScaling", _scan_autoscaling),
    ("CloudWatch", _scan_cloudwatch),
    ("CloudTrail", _scan_cloudtrail),
    ("Config", _scan_config),
    ("Lambda", _scan_lambda),
    ("ECS", _scan_ecs),
    ("EKS", _scan_eks),
    ("ECR", _scan_ecr),
    ("RDS", _scan_rds),
    ("DynamoDB", _scan_dynamodb),
    ("KMS", _scan_kms),
    ("SecretsManager", _scan_secrets_manager),
    ("SSM", _scan_ssm),
    ("GuardDuty", _scan_guardduty),
    ("SecurityHub", _scan_security_hub),
    ("WAF", _scan_waf),
    ("CodePipeline", _scan_codepipeline),
    ("CodeBuild", _scan_codebuild),
    ("CloudFormation", _scan_cloudformation),
    ("EventBridge", _scan_eventbridge),
]

GLOBAL_SCANNERS: list[tuple[str, Callable[[boto3.Session], list[dict[str, Any]]]]] = [
    ("IAM", _scan_iam),
    ("S3", _scan_s3),
    ("Route53", _scan_route53),
    ("Shield", _scan_shield),
]


def scan_all_services() -> dict[str, Any]:
    """Scan all supported AWS services and return normalized resources."""
    session = _session()
    regions = get_scan_regions(session)
    resources: list[dict[str, Any]] = []
    scan_errors: list[str] = []

    for service_name, scanner in GLOBAL_SCANNERS:
        resources.extend(_safe_scan(service_name, lambda s=scanner: s(session), scan_errors))

    for region in regions:
        for service_name, scanner in REGIONAL_SCANNERS:
            resources.extend(
                _safe_scan(
                    f"{service_name}@{region}",
                    lambda s=scanner, r=region: s(r, session),
                    scan_errors,
                )
            )

    services_scanned = sorted({resource["service"] for resource in resources if resource.get("service")})

    return {
        "resources": resources,
        "services_scanned": services_scanned,
        "regions_scanned": regions,
        "scan_errors": scan_errors,
    }


def discover_resource_groups() -> list[str]:
    """Discover resource group names from tags, plus the all-services group."""
    groups = {"all-services"}
    session = _session()
    region = session.region_name or os.getenv("AWS_DEFAULT_REGION", "us-east-1")

    try:
        tagging = _client("resourcegroupstaggingapi", session, region)
        paginator = tagging.get_paginator("get_resources")
        for page in paginator.paginate():
            for item in page.get("ResourceTagMappingList", []):
                for tag in item.get("Tags", []):
                    key = tag.get("Key", "")
                    value = tag.get("Value", "")
                    if key in {"ResourceGroup", "resource-group", "aws:resource-group"} and value:
                        groups.add(value)
                    if key == "Environment" and value:
                        groups.add(value)
    except Exception:
        pass

    return sorted(groups)


def filter_resources_by_group(
    resources: list[dict[str, Any]],
    resource_group: str,
) -> list[dict[str, Any]]:
    if resource_group == "all-services":
        return resources

    filtered: list[dict[str, Any]] = []
    for resource in resources:
        tags = resource.get("tags", {})
        tag_group = (
            tags.get("ResourceGroup")
            or tags.get("resource-group")
            or tags.get("Environment")
            or ""
        )
        name = str(resource.get("name", ""))
        if tag_group == resource_group or resource_group in name:
            filtered.append(resource)
    return filtered
