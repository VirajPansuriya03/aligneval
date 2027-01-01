import fakeredis
import pytest
import redis
from aligneval.api import create_app
from aligneval.scoring import Turn, python_syntax, required_terms, token_f1, turn_structure
from aligneval.storage import Cache, Store
from fastapi.testclient import TestClient

PAYLOAD = {
    "turns": [
        {"role": "user", "content": "What is the capital of France?"},
        {"role": "assistant", "content": "The capital is Paris."},
    ],
    "golden_answer": "The capital is Paris.",
    "rubric": [
        {"check": "exact_match", "weight": 3},
        {"check": "required_terms", "terms": ["Paris", "France"]},
    ],
}


def client_with(tmp_path, redis_client):
    store = Store(f"sqlite:///{tmp_path}/test.db")
    return TestClient(create_app(store, Cache(redis_client)))


@pytest.fixture
def client(tmp_path):
    return client_with(tmp_path, fakeredis.FakeRedis())


def test_token_f1():
    assert token_f1("a b c", "a b c")[0] == 1
    assert token_f1("a b", "a c")[0] == pytest.approx(0.5)
    assert token_f1("x", "y")[0] == 0


def test_required_terms_reports_missing():
    score, feedback = required_terms("Uses Redis", ["redis", "celery"])
    assert score == 0.5
    assert "celery" in feedback


@pytest.mark.parametrize(
    ("roles", "expected"),
    [("system user assistant", 1), ("user user assistant", 0), ("assistant", 0)],
)
def test_turn_structure(roles, expected):
    assert turn_structure([Turn(role=r, content="x") for r in roles.split()])[0] == expected


def test_python_syntax():
    good, bad = "```python\nx = 1\n```", "```python\nx =\n```"
    assert python_syntax(good)[0] == 1
    assert python_syntax(good + "\n" + bad)[0] == 0.5
    assert python_syntax("no code")[0] == 0


def test_weighted_score_and_lookup(client):
    created = client.post("/evaluations", json=PAYLOAD)
    assert created.status_code == 201
    body = created.json()
    assert body["score"] == 0.875  # (3 * 1.0 + 1 * 0.5) / 4
    assert body["passed"] is True
    assert client.get(f"/evaluations/{body['id']}").json()["score"] == 0.875


def test_second_request_is_cached(client):
    assert client.post("/evaluations", json=PAYLOAD).json()["cached"] is False
    assert client.post("/evaluations", json=PAYLOAD).json()["cached"] is True


def test_works_when_redis_is_down(tmp_path):
    class DownRedis:
        def get(self, *args, **kwargs):
            raise redis.ConnectionError

        set = get

    response = client_with(tmp_path, DownRedis()).post("/evaluations", json=PAYLOAD)
    assert response.status_code == 201


def test_rejects_bad_input(client):
    no_answer = PAYLOAD | {"turns": PAYLOAD["turns"][:1]}
    no_terms = PAYLOAD | {"rubric": [{"check": "required_terms"}]}
    assert client.post("/evaluations", json=no_answer).status_code == 422
    assert client.post("/evaluations", json=no_terms).status_code == 422
    assert client.get("/evaluations/missing").status_code == 404
