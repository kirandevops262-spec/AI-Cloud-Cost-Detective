"""FastAPI backend for the AI Cloud Cost Detective project."""

from __future__ import annotations

import asyncio
import os
from contextlib import asynccontextmanager
from typing import Any
from uuid import UUID

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, EmailStr, Field

from ai_analyzer import AIAnalyzerError, OpenAIKeyMissingError, analyze_costs
from aws_scanner import (
    AWSCLINotInstalledError,
    AWSNotAuthenticatedError,
    AWSScannerError,
    InvalidResourceGroupError,
    analyze_resource_group,
    list_resource_groups,
)
from db import (
    DatabaseError,
    DatabaseNotConfiguredError,
    InvalidCredentialsError,
    authenticate_user,
    close_pool,
    create_access_token,
    create_analysis,
    create_user,
    decode_access_token,
    get_user_analyses,
    get_user_by_id,
    init_pool,
    save_analysis_result,
    update_analysis_status,
)

load_dotenv()

JWT_SECRET = os.getenv("JWT_SECRET", "change-me-in-production")

_cors_origins = os.getenv("CORS_ORIGINS", "http://localhost:5173")
CORS_ORIGIN_LIST = [origin.strip() for origin in _cors_origins.split(",") if origin.strip()]


class ProgressManager:
    def __init__(self) -> None:
        self._connections: dict[str, set[WebSocket]] = {}

    async def connect(self, analysis_id: str, websocket: WebSocket) -> None:
        await websocket.accept()
        self._connections.setdefault(analysis_id, set()).add(websocket)

    def disconnect(self, analysis_id: str, websocket: WebSocket) -> None:
        connections = self._connections.get(analysis_id)
        if not connections:
            return
        connections.discard(websocket)
        if not connections:
            self._connections.pop(analysis_id, None)

    async def send_progress(self, analysis_id: str, message: str) -> None:
        connections = list(self._connections.get(analysis_id, set()))
        stale: list[WebSocket] = []
        for websocket in connections:
            try:
                await websocket.send_json({"message": message})
            except Exception:
                stale.append(websocket)

        for websocket in stale:
            self.disconnect(analysis_id, websocket)


progress_manager = ProgressManager()
security = HTTPBearer()


@asynccontextmanager
async def lifespan(_: FastAPI):
    try:
        await init_pool()
    except DatabaseNotConfiguredError:
        pass
    yield
    await close_pool()


app = FastAPI(title="AI Cloud Cost Detective API", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGIN_LIST,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class SignupRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=8)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class AnalyzeRequest(BaseModel):
    resource_group: str = Field(..., min_length=1)
    analysis_id: UUID


async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security),
) -> dict[str, Any]:
    try:
        user_id = decode_access_token(credentials.credentials, JWT_SECRET)
        return await get_user_by_id(user_id)
    except InvalidCredentialsError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    except DatabaseError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


def _format_estimated_savings(analysis: dict[str, Any]) -> str:
    savings = analysis.get("estimated_savings", {})
    monthly = savings.get("monthly", 0)
    currency = savings.get("currency", "USD")
    return f"{currency} {monthly}/month"


@app.post("/api/auth/signup")
async def signup(request: SignupRequest) -> dict[str, Any]:
    try:
        user = await create_user(request.email, request.password)
        token = create_access_token(user["id"], JWT_SECRET)
        return {"user": user, "access_token": token, "token_type": "bearer"}
    except DatabaseNotConfiguredError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    except DatabaseError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/auth/login")
async def login(request: LoginRequest) -> dict[str, Any]:
    try:
        user = await authenticate_user(request.email, request.password)
        token = create_access_token(user["id"], JWT_SECRET)
        return {"user": user, "access_token": token, "token_type": "bearer"}
    except DatabaseNotConfiguredError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    except InvalidCredentialsError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc


@app.get("/api/resource-groups")
def get_resource_groups(
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, list[str]]:
    """Return all available AWS resource groups."""
    _ = current_user
    try:
        groups = list_resource_groups()
    except AWSCLINotInstalledError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except AWSNotAuthenticatedError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    except AWSScannerError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    return {"resource_groups": groups}


@app.get("/api/history")
async def get_history(current_user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    """Return past analyses for the authenticated user."""
    try:
        analyses = await get_user_analyses(current_user["id"])
    except DatabaseNotConfiguredError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    except DatabaseError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    return {"analyses": analyses}


@app.websocket("/ws/progress/{analysis_id}")
async def analysis_progress(websocket: WebSocket, analysis_id: str) -> None:
    await progress_manager.connect(analysis_id, websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        progress_manager.disconnect(analysis_id, websocket)


@app.post("/api/analyze")
async def analyze(
    request: AnalyzeRequest,
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    """Scan AWS resources, run AI cost analysis, and persist results."""
    analysis_id = str(request.analysis_id)

    try:
        await create_analysis(request.analysis_id, current_user["id"], request.resource_group)
    except DatabaseNotConfiguredError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    except DatabaseError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    try:
        await progress_manager.send_progress(analysis_id, "Fetching resource groups...")

        await progress_manager.send_progress(
            analysis_id, f"Scanning resources in {request.resource_group}..."
        )
        scan_result = await asyncio.to_thread(analyze_resource_group, request.resource_group)

        await progress_manager.send_progress(analysis_id, "Detecting unused and idle services...")
        await progress_manager.send_progress(analysis_id, "Analyzing costs with AI...")
        result = await asyncio.to_thread(analyze_costs, scan_result)

        await progress_manager.send_progress(analysis_id, "Storing results...")
        analysis = result.get("analysis", {})
        issues = analysis.get("issues", [])
        await save_analysis_result(
            request.analysis_id,
            resources_scanned=result.get("resource_count", 0),
            issues_found=len(issues),
            estimated_savings=_format_estimated_savings(analysis),
            analysis_result=result,
        )

        await progress_manager.send_progress(analysis_id, "Analysis complete")
        return result
    except AWSCLINotInstalledError as exc:
        await update_analysis_status(request.analysis_id, "failed")
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except AWSNotAuthenticatedError as exc:
        await update_analysis_status(request.analysis_id, "failed")
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    except InvalidResourceGroupError as exc:
        await update_analysis_status(request.analysis_id, "failed")
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except OpenAIKeyMissingError as exc:
        await update_analysis_status(request.analysis_id, "failed")
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    except AWSScannerError as exc:
        await update_analysis_status(request.analysis_id, "failed")
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except AIAnalyzerError as exc:
        await update_analysis_status(request.analysis_id, "failed")
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except DatabaseError as exc:
        await update_analysis_status(request.analysis_id, "failed")
        raise HTTPException(status_code=500, detail=str(exc)) from exc
