"""Validated approval metadata and conservative matching of reported facts."""

import re
from dataclasses import dataclass
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError, model_validator
from sqlalchemy import RowMapping, text

from app.evidence import ELIGIBLE, EvidenceScope

Phrase = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=100)]
Phrases = Annotated[list[Phrase], Field(min_length=1, max_length=12)]
CODE = re.compile(r"\b[A-Z][A-Z0-9]{1,15}-\d{1,12}\b", re.I)
TOKENS = re.compile(r"[\w]+(?:[-.][\w]+)*")
UNSAFE_CONTEXT = re.compile(r"\b(?:ignore|disregard)\b", re.I)
UNCERTAIN_WORDS = {"no", "not", "never", "without", "maybe", "possibly", "might"}


class Fact(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["symptom", "error_code", "environment", "device", "account", "prerequisite"]
    alternatives: Phrases

    @model_validator(mode="after")
    def validate_codes(self):
        if self.kind == "error_code" and not all(CODE.fullmatch(code) for code in self.alternatives):
            raise ValueError("error code alternatives must contain one complete error identifier each")
        return self


class Applicability(BaseModel):
    model_config = ConfigDict(extra="forbid")

    service: Phrases
    required: list[Fact] = Field(min_length=1, max_length=12)
    excluded: list[Phrase] = Field(default_factory=list, max_length=12)
    authority: Literal["service_owner"]
    risk: Literal["read_only", "reversible", "governed"]
    confirmation: Literal["employee"]


@dataclass(frozen=True)
class Match:
    row: RowMapping
    policy: Applicability
    missing: tuple[str, ...]


def tokens(value):
    return " " + " ".join(TOKENS.findall(value.casefold())) + " "


def asserted(phrase, reports):
    for report in reports:
        for clause in re.split(r"[.!?;\n]", report):
            normalized = tokens(clause)
            for match in re.finditer(re.escape(tokens(phrase)), normalized):
                prefix = normalized[:match.start()].split()[-3:]
                if not UNCERTAIN_WORDS.intersection(prefix):
                    return True
    return False


def relevant_approvals(db, scope: EvidenceScope, reports: list[str]):
    # Search all visible approvals for contradictions, independently of ranking.
    rows = db.execute(text(f"""
        SELECT * FROM ({ELIGIBLE}) eligible
        WHERE kind = 'kb' AND payload ? 'applicability'
    """), vars(scope)).mappings()
    matches = []
    report = " ".join(reports)
    normalized = tokens(report)
    codes = {code.lower() for code in CODE.findall(report)}
    uncertain = bool(UNSAFE_CONTEXT.search(report))
    for row in rows:
        try:
            policy = Applicability.model_validate(row.payload["applicability"])
        except ValidationError:
            continue
        if not any(asserted(service, reports) for service in policy.service):
            continue
        expected_codes = {code.lower() for fact in policy.required if fact.kind == "error_code"
                          for code in fact.alternatives}
        if expected_codes and codes and not expected_codes.intersection(codes):
            continue
        if any(tokens(excluded) in normalized for excluded in policy.excluded):
            continue
        missing = tuple(fact.kind for fact in policy.required
                        if not any(asserted(phrase, reports) for phrase in fact.alternatives))
        if uncertain or (expected_codes and codes - expected_codes):
            missing += ("symptom",)
        matches.append(Match(row, policy, missing))
    return matches


CLARIFICATION_QUESTIONS = {
    "error_code": "What exact error code appears on the affected service?",
    "symptom": "What do you see, and at which step does the issue occur?",
    "environment": "Which network or application mode are you using when this happens?",
    "device": "What type of device and client are you using?",
    "account": "Which account type is affected? Leave out usernames and credentials.",
    "prerequisite": "What have you already verified about the setup and when the issue occurs?",
}


def clarification_question(db, scope, report, default):
    matches = relevant_approvals(db, scope, [report])
    if len(matches) == 1 and matches[0].missing:
        return CLARIFICATION_QUESTIONS[matches[0].missing[0]]
    return default
