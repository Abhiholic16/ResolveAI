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


class SupportingSection(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    source_id: Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9-]{0,63}$")]
    version: int = Field(ge=1, le=100000)
    section_id: Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9-]{0,63}:[1-9][0-9]*$")]


class Applicability(BaseModel):
    model_config = ConfigDict(extra="forbid")

    service: Phrases
    required: list[Fact] = Field(min_length=1, max_length=12)
    excluded: list[Phrase] = Field(default_factory=list, max_length=12)
    authority: Literal["service_owner"]
    risk: Literal["read_only", "reversible", "governed"]
    confirmation: Literal["employee"]
    supporting_sections: list[SupportingSection] = Field(default_factory=list, max_length=4)

    @model_validator(mode="after")
    def unique_support(self):
        if len(set(self.supporting_sections)) != len(self.supporting_sections):
            raise ValueError("supporting sections must be distinct")
        return self


@dataclass(frozen=True)
class Match:
    row: RowMapping
    policy: Applicability
    missing: tuple[str, ...]


def tokens(value):
    return " " + " ".join(TOKENS.findall(value.casefold())) + " "


def fact_prefixes(phrase, reports):
    for report in reports:
        for clause in re.split(r"[.!?;\n]", report):
            normalized = tokens(clause)
            for match in re.finditer(re.escape(tokens(phrase)), normalized):
                yield normalized[:match.start()].split()[-3:]


def asserted(phrase, reports):
    return any(not UNCERTAIN_WORDS.intersection(prefix) for prefix in fact_prefixes(phrase, reports))


def conflicting_reports(policies, reports):
    if len({code.casefold() for report in reports for code in CODE.findall(report)}) > 1:
        return True
    denied = {"no", "not", "never", "without"}
    for policy in policies:
        for fact in policy.required:
            if any(asserted(phrase, reports) for phrase in fact.alternatives) and any(
                denied.intersection(prefix)
                for phrase in fact.alternatives for prefix in fact_prefixes(phrase, reports)
            ):
                return True
    return False


def named_service(service, reports):
    # A negative symptom can precede a positive service reference ("no output in Atlas").
    # Keep local negation for the service itself, and the stricter rule for required facts.
    for report in reports:
        for clause in re.split(r"[.!?;\n]", report):
            normalized = tokens(clause)
            for match in re.finditer(re.escape(tokens(service)), normalized):
                prefix = normalized[:match.start()].split()
                if prefix and prefix[-1] in UNCERTAIN_WORDS:
                    continue
                if (len(prefix) >= 2 and prefix[-1] in {"in", "with", "on", "using", "the"}
                        and prefix[-2] in UNCERTAIN_WORDS):
                    continue
                return True
    return False


def reviewed_approvals(db, scope):
    # Use only currently visible, reviewed KB metadata.
    rows = db.execute(text(f"""
        SELECT * FROM ({ELIGIBLE}) eligible
        WHERE kind = 'kb' AND payload ? 'applicability'
    """), vars(scope)).mappings()
    yield from validated_approvals(rows)


def withdrawn_approvals(db, scope, opened_at):
    # These rows are policy history only. Their content is never retrieved or cited.
    rows = db.execute(text("""
        SELECT c.id, c.payload, d.category
        FROM evidence_documents d JOIN evidence_chunks c USING (organization_id, source_id, version)
        WHERE d.organization_id=:organization_id AND d.kind='kb' AND d.policy='self_help'
          AND d.revoked_at>=:opened_at AND c.payload ? 'applicability'
    """), {"organization_id": scope.organization_id, "opened_at": opened_at}).mappings()
    yield from validated_approvals(rows)


def validated_approvals(rows):
    for row in rows:
        try:
            policy = Applicability.model_validate(row.payload["applicability"])
        except ValidationError:
            continue
        yield row, policy


def named_approvals(approvals, reports):
    return [(row, policy) for row, policy in approvals
            if any(named_service(service, reports) for service in policy.service)]


def service_approvals(db, scope, reports):
    return named_approvals(reviewed_approvals(db, scope), reports)


FAMILY_QUESTIONS = {
    "connectivity": (("VPN", "virtual private network"), "Which VPN client or service is affected?"),
    "identity_access": (("MFA", "multi-factor authentication", "single sign-on"),
                        "Which sign-in service or application is affected?"),
    "email_collaboration": (("email", "mailbox"), "Which email application or service is affected?"),
}


def service_family(approvals, reports):
    supported = {row.category for row, policy in approvals if policy.risk != "governed"}
    matches = [(category, question) for category, (terms, question) in FAMILY_QUESTIONS.items()
               if category in supported and any(named_service(term, reports) for term in terms)]
    return matches[0] if len(matches) == 1 else (None, None)


def relevant_approvals(db, scope: EvidenceScope, reports: list[str]):
    return matching_approvals(service_approvals(db, scope, reports), reports)


def matching_approvals(approvals, reports):
    matches = []
    report = " ".join(reports)
    normalized = tokens(report)
    codes = {code.lower() for code in CODE.findall(report)}
    uncertain = bool(UNSAFE_CONTEXT.search(report))
    for row, policy in approvals:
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
    reviewed = list(reviewed_approvals(db, scope))
    named = named_approvals(reviewed, [report])
    if not named:
        _, question = service_family(reviewed, [report])
        return question or default
    matches = matching_approvals(named, [report])
    return next_fact_question(matches, set()) or default


def next_fact_question(matches, asked):
    candidates = [set(match.missing) for match in matches if match.policy.risk != "governed"]
    if not candidates or any(not missing for missing in candidates):
        return None
    supported = set().union(*candidates)
    return next((question for kind, question in CLARIFICATION_QUESTIONS.items()
                 if kind in supported and question not in asked), None)


def supporting_evidence(db, scope, row):
    if "applicability" not in row.payload:
        return []
    policy = Applicability.model_validate(row.payload["applicability"])
    sources = []
    for ref in policy.supporting_sections:
        support = db.execute(text(f"""
            SELECT id, source_id, version, section_id, title, body
            FROM ({ELIGIBLE}) eligible WHERE kind = 'kb'
                AND source_id = :source_id AND version = :version AND section_id = :section_id
                AND id <> :primary
        """), vars(scope) | ref.model_dump() | {"primary": row.id}).mappings().one_or_none()
        if support is None:
            return None
        sources.append(support)
    return sources
