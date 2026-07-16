"""End-to-end API integration tests with mocked external services."""

from __future__ import annotations

import os
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from fastapi.testclient import TestClient

os.environ.setdefault("JWT_SECRET", "test-secret")
os.environ.setdefault("DATABASE_URL", "postgresql://test:test@localhost:5432/test")

from main import app  # noqa: E402

client = TestClient(app)

MOCK_SCAN = {
    "resource_group": "prod-web",
    "resource_count": 2,
    "resources": [
        {"type": "ec2:instance", "service": "EC2", "name": "web-01", "location": "us-east-1", "sku": "t3.large", "tags": {}},
    ],
    "services_detected": ["EC2", "VPC", "S3", "Lambda", "RDS"],
    "supported_services": ["EC2", "VPC", "S3"],
}

MOCK_ANALYSIS = {
    "resource_group": "prod-web",
    "resource_count": 2,
    "resources": MOCK_SCAN["resources"],
    "analysis": {
        "summary": "Found over-provisioned instances.",
        "issues": [
            {
                "title": "Oversized EC2 instance",
                "description": "Instance is larger than workload requires.",
                "severity": "high",
                "issue_type": "over-provisioned",
                "resource_name": "web-01",
                "resource_type": "ec2:instance",
                "estimated_monthly_savings": 80.0,
                "fix_command": "aws ec2 modify-instance-attribute --instance-id i-123",
            }
        ],
        "estimated_savings": {"monthly": 80.0, "annual": 960.0, "currency": "USD"},
        "fix_commands": [],
    },
}


def test_signup_login_analyze_history_flow() -> None:
    email = f"user-{uuid4().hex[:8]}@example.com"
    password = "password123"

    with (
        patch("main.init_pool", new_callable=AsyncMock),
        patch("main.close_pool", new_callable=AsyncMock),
        patch("main.create_user", new_callable=AsyncMock) as create_user,
        patch("main.authenticate_user", new_callable=AsyncMock) as authenticate_user,
        patch("main.get_user_by_id", new_callable=AsyncMock) as get_user_by_id,
        patch("main.create_analysis", new_callable=AsyncMock),
        patch("main.save_analysis_result", new_callable=AsyncMock),
        patch("main.update_analysis_status", new_callable=AsyncMock),
        patch("main.get_user_analyses", new_callable=AsyncMock) as get_user_analyses,
        patch("main.list_resource_groups", return_value=["prod-web", "staging"]),
        patch("main.analyze_resource_group", return_value=MOCK_SCAN),
        patch("main.analyze_costs", return_value=MOCK_ANALYSIS),
    ):
        user = {"id": 1, "email": email, "created_at": "2026-07-16T00:00:00Z"}
        create_user.return_value = user
        authenticate_user.return_value = user
        get_user_by_id.return_value = user
        get_user_analyses.return_value = [
            {
                "id": str(uuid4()),
                "resource_group": "prod-web",
                "resources_scanned": 2,
                "issues_found": 1,
                "estimated_savings": "USD 80.0/month",
                "analysis_result": MOCK_ANALYSIS,
                "status": "completed",
                "created_at": "2026-07-16T00:00:00Z",
            }
        ]

        signup = client.post("/api/auth/signup", json={"email": email, "password": password})
        assert signup.status_code == 200
        token = signup.json()["access_token"]

        login = client.post("/api/auth/login", json={"email": email, "password": password})
        assert login.status_code == 200

        headers = {"Authorization": f"Bearer {token}"}

        groups = client.get("/api/resource-groups", headers=headers)
        assert groups.status_code == 200
        assert groups.json()["resource_groups"] == ["prod-web", "staging"]

        unauth = client.get("/api/resource-groups")
        assert unauth.status_code == 401

        analysis_id = str(uuid4())
        analyze = client.post(
            "/api/analyze",
            headers=headers,
            json={"resource_group": "prod-web", "analysis_id": analysis_id},
        )
        assert analyze.status_code == 200
        body = analyze.json()
        assert body["resource_group"] == "prod-web"
        assert body["analysis"]["issues"][0]["issue_type"] == "over-provisioned"

        history = client.get("/api/history", headers=headers)
        assert history.status_code == 200
        assert len(history.json()["analyses"]) == 1
        assert history.json()["analyses"][0]["resource_group"] == "prod-web"


if __name__ == "__main__":
    test_signup_login_analyze_history_flow()
    print("integration test passed")
