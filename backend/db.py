"""PostgreSQL database connection, schema, and queries."""

from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID

import asyncpg
from passlib.context import CryptContext

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

_pool: asyncpg.Pool | None = None


class DatabaseError(Exception):
    """Base error for database operations."""


class DatabaseNotConfiguredError(DatabaseError):
    """Raised when DATABASE_URL is missing."""


class UserNotFoundError(DatabaseError):
    """Raised when a user record does not exist."""


class InvalidCredentialsError(DatabaseError):
    """Raised when email/password verification fails."""


def _get_database_url() -> str:
    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        raise DatabaseNotConfiguredError(
            "DATABASE_URL is not set. Copy .env.example to .env and configure PostgreSQL."
        )
    return database_url


async def init_pool() -> asyncpg.Pool:
    """Create the connection pool and ensure tables exist."""
    global _pool
    if _pool is None:
        _pool = await asyncpg.create_pool(_get_database_url(), min_size=1, max_size=10)
        await create_tables(_pool)
    return _pool


async def close_pool() -> None:
    """Close the connection pool."""
    global _pool
    if _pool is not None:
        await _pool.close()
        _pool = None


async def get_pool() -> asyncpg.Pool:
    if _pool is None:
        return await init_pool()
    return _pool


async def create_tables(pool: asyncpg.Pool) -> None:
    async with pool.acquire() as connection:
        await connection.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id SERIAL PRIMARY KEY,
                email VARCHAR(255) UNIQUE NOT NULL,
                password_hash VARCHAR(255) NOT NULL,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
            """
        )
        await connection.execute(
            """
            CREATE TABLE IF NOT EXISTS analyses (
                id UUID PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                resource_group VARCHAR(255) NOT NULL,
                resources_scanned INTEGER NOT NULL DEFAULT 0,
                issues_found INTEGER NOT NULL DEFAULT 0,
                estimated_savings TEXT,
                analysis_result JSONB,
                status VARCHAR(50) NOT NULL DEFAULT 'pending',
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
            """
        )


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    return pwd_context.verify(password, password_hash)


async def create_user(email: str, password: str) -> dict[str, Any]:
    pool = await get_pool()
    password_hash = hash_password(password)

    try:
        row = await pool.fetchrow(
            """
            INSERT INTO users (email, password_hash)
            VALUES ($1, $2)
            RETURNING id, email, created_at
            """,
            email.lower().strip(),
            password_hash,
        )
    except asyncpg.UniqueViolationError as exc:
        raise DatabaseError("A user with this email already exists.") from exc

    return dict(row)


async def authenticate_user(email: str, password: str) -> dict[str, Any]:
    pool = await get_pool()
    row = await pool.fetchrow(
        "SELECT id, email, password_hash, created_at FROM users WHERE email = $1",
        email.lower().strip(),
    )
    if row is None or not verify_password(password, row["password_hash"]):
        raise InvalidCredentialsError("Invalid email or password.")

    return {
        "id": row["id"],
        "email": row["email"],
        "created_at": row["created_at"],
    }


async def get_user_by_id(user_id: int) -> dict[str, Any]:
    pool = await get_pool()
    row = await pool.fetchrow(
        "SELECT id, email, created_at FROM users WHERE id = $1",
        user_id,
    )
    if row is None:
        raise UserNotFoundError("User not found.")
    return dict(row)


async def create_analysis(
    analysis_id: UUID,
    user_id: int,
    resource_group: str,
    status: str = "in_progress",
) -> dict[str, Any]:
    pool = await get_pool()
    row = await pool.fetchrow(
        """
        INSERT INTO analyses (id, user_id, resource_group, status)
        VALUES ($1, $2, $3, $4)
        RETURNING id, user_id, resource_group, status, created_at
        """,
        analysis_id,
        user_id,
        resource_group,
        status,
    )
    return dict(row)


async def save_analysis_result(
    analysis_id: UUID,
    *,
    resources_scanned: int,
    issues_found: int,
    estimated_savings: str,
    analysis_result: dict[str, Any],
    status: str = "completed",
) -> None:
    pool = await get_pool()
    await pool.execute(
        """
        UPDATE analyses
        SET resources_scanned = $2,
            issues_found = $3,
            estimated_savings = $4,
            analysis_result = $5::jsonb,
            status = $6
        WHERE id = $1
        """,
        analysis_id,
        resources_scanned,
        issues_found,
        estimated_savings,
        json.dumps(analysis_result),
        status,
    )


async def update_analysis_status(analysis_id: UUID, status: str) -> None:
    pool = await get_pool()
    await pool.execute(
        "UPDATE analyses SET status = $2 WHERE id = $1",
        analysis_id,
        status,
    )


async def get_user_analyses(user_id: int) -> list[dict[str, Any]]:
    pool = await get_pool()
    rows = await pool.fetch(
        """
        SELECT
            id,
            resource_group,
            resources_scanned,
            issues_found,
            estimated_savings,
            analysis_result,
            status,
            created_at
        FROM analyses
        WHERE user_id = $1
        ORDER BY created_at DESC
        """,
        user_id,
    )

    history: list[dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        item["id"] = str(item["id"])
        if isinstance(item.get("analysis_result"), str):
            item["analysis_result"] = json.loads(item["analysis_result"])
        history.append(item)
    return history


def create_access_token(user_id: int, secret_key: str, expires_minutes: int = 60) -> str:
    from jose import jwt

    expire = datetime.now(timezone.utc) + timedelta(minutes=expires_minutes)
    payload = {"sub": str(user_id), "exp": expire}
    return jwt.encode(payload, secret_key, algorithm="HS256")


def decode_access_token(token: str, secret_key: str) -> int:
    from jose import JWTError, jwt

    try:
        payload = jwt.decode(token, secret_key, algorithms=["HS256"])
        user_id = int(payload["sub"])
    except (JWTError, KeyError, TypeError, ValueError) as exc:
        raise InvalidCredentialsError("Invalid or expired access token.") from exc
    return user_id
