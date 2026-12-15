"""HTTP contracts for the optional source-grounded assistant."""
from __future__ import annotations

from typing import Literal
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator

from .documents import DocumentStore
from .intelligence import IntelligenceService


class ConversationTurn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Literal["user", "assistant"]
    content: str = Field(max_length=1500)


class ChatQuestion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str = Field(min_length=1, max_length=2000)
    project: str = Field(default="", max_length=200)
    history: list[ConversationTurn] = Field(default_factory=list, max_length=6)

    @field_validator("question")
    @classmethod
    def meaningful_question(cls, value):
        if not value.strip():
            raise ValueError("Enter a question.")
        return value.strip()


class ReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project: str = Field(default="", max_length=200)


def register_intelligence_routes(app: FastAPI, store: DocumentStore, snapshot_loader, *,
                                 service: IntelligenceService | None = None) -> IntelligenceService:
    intelligence = service or IntelligenceService(store, snapshot_loader)
    app.state.intelligence = intelligence

    @app.get("/api/intelligence/status")
    def intelligence_status():
        return intelligence.status()

    @app.post("/api/chat")
    def chat(body: ChatQuestion):
        try:
            return intelligence.ask(body.question, body.project, [turn.model_dump() for turn in body.history])
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.post("/api/intelligence/review/{identifier}")
    def review_document(identifier: str, body: ReviewRequest = ReviewRequest()):
        try:
            return intelligence.review_document(identifier, body.project)
        except KeyError as exc:
            raise HTTPException(404, "Document not found.") from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    return intelligence
