"""FastAPI backend for the AI Cloud Cost Detective project."""

from __future__ import annotations

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from ai_analyzer import AIAnalyzerError, OpenAIKeyMissingError, analyze_costs
from aws_scanner import (
    AWSCLINotInstalledError,
    AWSNotAuthenticatedError,
    AWSScannerError,
    InvalidResourceGroupError,
    analyze_resource_group,
    list_resource_groups,
)

load_dotenv()

app = FastAPI(title="AI Cloud Cost Detective API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class AnalyzeRequest(BaseModel):
    resource_group: str = Field(..., min_length=1)


@app.get("/api/resource-groups")
def get_resource_groups() -> dict[str, list[str]]:
    """Return all available AWS resource groups."""
    try:
        groups = list_resource_groups()
    except AWSCLINotInstalledError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except AWSNotAuthenticatedError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    except AWSScannerError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    return {"resource_groups": groups}


@app.post("/api/analyze")
def analyze(request: AnalyzeRequest) -> dict:
    """Scan AWS resources and run AI-powered cost analysis."""
    try:
        scan_result = analyze_resource_group(request.resource_group)
        return analyze_costs(scan_result)
    except AWSCLINotInstalledError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except AWSNotAuthenticatedError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    except InvalidResourceGroupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except OpenAIKeyMissingError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    except AWSScannerError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except AIAnalyzerError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
