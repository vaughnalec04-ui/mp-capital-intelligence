"""Provider-neutral output contracts; validated again after JSON generation."""
from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, ConfigDict, Field


class StrictOutput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class EvidenceUse(StrictOutput):
    evidence_id: str = Field(min_length=1, max_length=40)
    quote: str = Field(min_length=12, max_length=1600)


class GroundedClaim(StrictOutput):
    text: str = Field(min_length=1, max_length=1800)
    evidence: list[EvidenceUse] = Field(min_length=1, max_length=6)


class ChatOutput(StrictOutput):
    claims: list[GroundedClaim] = Field(max_length=6)
    insufficient: bool
    limitations: list[str] = Field(max_length=6)


class ReviewFinding(StrictOutput):
    title: str = Field(min_length=1, max_length=180)
    description: str = Field(min_length=1, max_length=1800)
    category: Literal["contract_ambiguity", "scope_discrepancy", "unusual_narrative",
                      "cross_document_inconsistency", "unsupported_charge", "commercial_risk"]
    severity: Literal["high", "medium", "low"]
    evidence: list[EvidenceUse] = Field(min_length=1, max_length=6)
    expected: str | None
    observed: str | None
    next_steps: list[str] = Field(min_length=1, max_length=4)


class ReviewOutput(StrictOutput):
    findings: list[ReviewFinding] = Field(max_length=6)
    limitations: list[str] = Field(max_length=6)


def portable_schema(model: type[BaseModel]) -> dict:
    """Use the common JSON-Schema subset; Python retains all stricter bounds."""
    def clean(value):
        if isinstance(value, dict):
            return {key: ({name: clean(definition) for name, definition in item.items()}
                          if key in {"properties", "$defs"} else clean(item))
                    for key, item in value.items()
                    if key not in {"title", "minLength", "maxLength", "minItems", "maxItems", "minimum", "maximum"}}
        if isinstance(value, list):
            return [clean(item) for item in value]
        return value
    return clean(model.model_json_schema())

