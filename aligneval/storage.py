"""Saved evaluations (PostgreSQL or SQLite) and an optional Redis cache."""

import hashlib
import logging
import uuid

import redis
from sqlalchemy import JSON, Column, DateTime, MetaData, String, Table, create_engine, func, select

from .scoring import EvaluationRequest, EvaluationResult

log = logging.getLogger(__name__)
metadata = MetaData()
evaluations = Table(
    "evaluations",
    metadata,
    Column("id", String(36), primary_key=True),
    Column("request", JSON, nullable=False),
    Column("result", JSON, nullable=False),
    Column("created_at", DateTime(timezone=True), server_default=func.now(), nullable=False),
)


class Store:
    def __init__(self, database_url: str):
        self.engine = create_engine(database_url, pool_pre_ping=True)
        metadata.create_all(self.engine)

    def save(self, request: EvaluationRequest, result: EvaluationResult) -> str:
        evaluation_id = str(uuid.uuid4())
        with self.engine.begin() as conn:
            conn.execute(
                evaluations.insert().values(
                    id=evaluation_id, request=request.model_dump(), result=result.model_dump()
                )
            )
        return evaluation_id

    def get(self, evaluation_id: str) -> EvaluationResult | None:
        query = select(evaluations.c.result).where(evaluations.c.id == evaluation_id)
        with self.engine.connect() as conn:
            row = conn.execute(query).first()
        return EvaluationResult.model_validate(row.result) if row else None


class Cache:
    """A cache failure is logged and treated as a miss."""

    def __init__(self, client: redis.Redis | None, ttl_seconds: int = 3600):
        self.client, self.ttl = client, ttl_seconds

    @staticmethod
    def key(request: EvaluationRequest) -> str:
        return "aligneval:v1:" + hashlib.sha256(request.model_dump_json().encode()).hexdigest()

    def get(self, request: EvaluationRequest) -> EvaluationResult | None:
        if self.client is None:
            return None
        try:
            raw = self.client.get(self.key(request))
        except redis.RedisError:
            log.warning("cache read failed", exc_info=True)
            return None
        return EvaluationResult.model_validate_json(raw) if raw else None

    def put(self, request: EvaluationRequest, result: EvaluationResult) -> None:
        if self.client is None:
            return
        try:
            self.client.set(self.key(request), result.model_dump_json(), ex=self.ttl)
        except redis.RedisError:
            log.warning("cache write failed", exc_info=True)
