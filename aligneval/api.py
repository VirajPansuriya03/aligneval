import os

import redis
from fastapi import FastAPI, HTTPException

from .scoring import EvaluationRequest, EvaluationResult, evaluate
from .storage import Cache, Store


class EvaluationResponse(EvaluationResult):
    id: str
    cached: bool = False


def create_app(store: Store, cache: Cache) -> FastAPI:
    app = FastAPI(title="AlignEval", version="0.1.0")

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/evaluations", status_code=201)
    def create_evaluation(request: EvaluationRequest) -> EvaluationResponse:
        result = cache.get(request)
        cached = result is not None
        if result is None:
            result = evaluate(request)
            cache.put(request, result)
        return EvaluationResponse(
            id=store.save(request, result), cached=cached, **result.model_dump()
        )

    @app.get("/evaluations/{evaluation_id}")
    def read_evaluation(evaluation_id: str) -> EvaluationResponse:
        result = store.get(evaluation_id)
        if result is None:
            raise HTTPException(status_code=404, detail="evaluation not found")
        return EvaluationResponse(id=evaluation_id, **result.model_dump())

    return app


def app_from_env() -> FastAPI:
    redis_url = os.getenv("REDIS_URL")
    client = redis.Redis.from_url(redis_url, socket_timeout=1) if redis_url else None
    return create_app(Store(os.getenv("DATABASE_URL", "sqlite:///aligneval.db")), Cache(client))
