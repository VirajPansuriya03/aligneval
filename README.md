# AlignEval

A small FastAPI service that scores multi-turn conversations against a golden answer, using a weighted rubric. Checks are deterministic, so the same input always gets the same score.

Status: first version, written in January 2027.

| Check | What it measures |
| --- | --- |
| `exact_match` | Final answer equals the golden answer, ignoring whitespace |
| `token_f1` | Word overlap with the golden answer |
| `required_terms` | Share of required terms found in the final answer |
| `turn_structure` | User and assistant turns alternate correctly |
| `python_syntax` | Share of fenced Python blocks that parse (code is never run) |

Results are stored in PostgreSQL. Redis caches repeated evaluations, and the API keeps working if Redis is down.

## Run

```bash
docker compose up --build
```

Interactive docs: http://localhost:8000/docs

Without Docker, it uses a local SQLite file:

```bash
pip install -e ".[dev]"
uvicorn --factory aligneval.api:app_from_env --reload
```

## Example

```bash
curl -X POST localhost:8000/evaluations -H "Content-Type: application/json" -d '{
  "turns": [
    {"role": "user", "content": "What is the capital of France?"},
    {"role": "assistant", "content": "The capital is Paris."}
  ],
  "golden_answer": "The capital is Paris.",
  "rubric": [
    {"check": "exact_match", "weight": 3},
    {"check": "required_terms", "terms": ["Paris", "France"]}
  ]
}'
```

The score is 0.875: full marks at weight 3, and half marks at weight 1 because "France" is missing.

## Configuration

| Variable | Default |
| --- | --- |
| `DATABASE_URL` | `sqlite:///aligneval.db` |
| `REDIS_URL` | not set (cache off) |

## Limits

- Text checks compare words, not meaning.
- The API has no authentication. Put it behind a gateway before exposing it.

## Test

```bash
pytest
```

## License

MIT
