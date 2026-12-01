"""Shared database and authentication fixtures for the delivery checks."""

import os
from pathlib import Path

from alembic.config import Config
from fastapi import Depends, FastAPI, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import create_engine
from sqlalchemy.engine import URL

from academy_learning.api import create_router


ROOT = Path(__file__).resolve().parents[1]
LEARNING = "/api/mini/academy/me/learning"
APPLICATIONS = "/api/mini/academy/me/applications"


def new_test_engine():
    socket = Path(os.environ["ACADEMY_PROOF_SOCKET"])
    if not socket.name.startswith("academy-proof-") or not (socket / "data" / "PG_VERSION").is_file():
        raise RuntimeError("Run this suite through run_proof.py to provision an isolated database.")
    return create_engine(URL.create(
        "postgresql+psycopg", username="academy_test", database="postgres", query={"host": str(socket)}
    ))


def config_for(connection, *, stdout=None):
    config = Config(str(ROOT / "alembic.ini"), stdout=stdout)
    config.attributes["connection"] = connection
    return config


def fixture_app(engine, actors, now):
    """Mount the production router with explicitly fictional bearer credentials."""
    app = FastAPI(title="Academy learning fixture")
    bearer = HTTPBearer(auto_error=False)

    def contact(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)):
        actor = actors.get(credentials.credentials) if credentials is not None else None
        if actor is None:
            raise HTTPException(401, "需要有效的联系人会话", headers={"WWW-Authenticate": "Bearer"})
        return actor

    app.include_router(create_router(engine, contact, lambda: now))
    return app
