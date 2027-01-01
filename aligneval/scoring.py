"""Deterministic rubric scoring. No model calls, so results are reproducible."""

import ast
import re
from collections import Counter
from typing import Literal

from pydantic import BaseModel, Field, model_validator

CheckName = Literal["exact_match", "token_f1", "required_terms", "turn_structure", "python_syntax"]


class Turn(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str = Field(max_length=100_000)


class Criterion(BaseModel):
    check: CheckName
    weight: float = Field(default=1.0, gt=0, le=100)
    terms: list[str] = Field(default_factory=list, description="Only for required_terms")

    @model_validator(mode="after")
    def terms_present(self):
        if self.check == "required_terms" and not self.terms:
            raise ValueError("required_terms needs at least one term")
        return self


class EvaluationRequest(BaseModel):
    turns: list[Turn] = Field(min_length=1, max_length=200)
    golden_answer: str = Field(max_length=100_000)
    rubric: list[Criterion] = Field(min_length=1, max_length=20)
    pass_threshold: float = Field(default=0.7, ge=0, le=1)

    @model_validator(mode="after")
    def ends_with_assistant(self):
        if self.turns[-1].role != "assistant":
            raise ValueError("the last turn must be from the assistant")
        return self


class CriterionResult(BaseModel):
    check: CheckName
    score: float
    weight: float
    feedback: str


class EvaluationResult(BaseModel):
    score: float
    passed: bool
    criteria: list[CriterionResult]


def _tokens(text: str) -> list[str]:
    return re.findall(r"\w+", text.lower())


def exact_match(answer: str, golden: str) -> tuple[float, str]:
    same = " ".join(answer.split()) == " ".join(golden.split())
    return float(same), "Matches the golden answer." if same else "Differs from the golden answer."


def token_f1(answer: str, golden: str) -> tuple[float, str]:
    got, want = Counter(_tokens(answer)), Counter(_tokens(golden))
    if not got or not want:
        return float(got == want), "One of the answers has no words."
    shared = (got & want).total()
    precision, recall = shared / got.total(), shared / want.total()
    f1 = 2 * precision * recall / (precision + recall) if shared else 0.0
    return f1, f"Precision {precision:.2f}, recall {recall:.2f}."


def required_terms(answer: str, terms: list[str]) -> tuple[float, str]:
    missing = [t for t in terms if t.lower() not in answer.lower()]
    feedback = f"Missing: {', '.join(missing)}." if missing else "All required terms are present."
    return 1 - len(missing) / len(terms), feedback


def turn_structure(turns: list[Turn]) -> tuple[float, str]:
    """System turns only at the start, then user and assistant alternate."""
    roles = [t.role for t in turns]
    while roles and roles[0] == "system":
        roles.pop(0)
    for i, role in enumerate(roles):
        expected = "user" if i % 2 == 0 else "assistant"
        if role != expected:
            return 0.0, f"Expected a {expected} turn but found {role}."
    return 1.0, "Turns alternate correctly."


def python_syntax(answer: str) -> tuple[float, str]:
    """Parse fenced Python blocks. Code is never executed."""
    blocks = re.findall(r"```(?:python|py)[ \t]*\n(.*?)```", answer, re.DOTALL)
    if not blocks:
        return 0.0, "No Python code block found."
    errors = []
    for number, block in enumerate(blocks, 1):
        try:
            ast.parse(block)
        except (SyntaxError, ValueError, RecursionError, MemoryError) as exc:
            errors.append(f"block {number}: {exc}")
    feedback = "; ".join(errors) if errors else "All Python blocks parse."
    return 1 - len(errors) / len(blocks), feedback


def evaluate(request: EvaluationRequest) -> EvaluationResult:
    answer = request.turns[-1].content
    results = []
    for c in request.rubric:
        if c.check == "exact_match":
            score, feedback = exact_match(answer, request.golden_answer)
        elif c.check == "token_f1":
            score, feedback = token_f1(answer, request.golden_answer)
        elif c.check == "required_terms":
            score, feedback = required_terms(answer, c.terms)
        elif c.check == "turn_structure":
            score, feedback = turn_structure(request.turns)
        else:
            score, feedback = python_syntax(answer)
        results.append(
            CriterionResult(
                check=c.check, score=round(score, 4), weight=c.weight, feedback=feedback
            )
        )
    total = sum(r.score * r.weight for r in results) / sum(r.weight for r in results)
    return EvaluationResult(
        score=round(total, 4), passed=total >= request.pass_threshold, criteria=results
    )
