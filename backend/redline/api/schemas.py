"""Request/response models for the HTTP API (the frontend's contract)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, EmailStr, Field

Role = Literal["owner", "reviewer", "viewer"]


class SignupIn(BaseModel):
    email: EmailStr
    name: str = Field(min_length=1, max_length=200)
    password: str = Field(min_length=8, max_length=200)


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class WorkspaceOut(BaseModel):
    id: str
    name: str
    role: Role


class UserOut(BaseModel):
    id: str
    email: str
    name: str
    workspaces: list[WorkspaceOut]


class WorkspaceIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)


class MemberOut(BaseModel):
    user_id: str
    email: str
    name: str
    role: Role
    joined_at: datetime


class MemberIn(BaseModel):
    email: EmailStr
    role: Role


class RoleIn(BaseModel):
    role: Role


class DocumentOut(BaseModel):
    id: str
    filename: str
    page_count: int
    pages: list[dict]  # [{width, height}] in PDF points, for highlight scaling


class ComparisonSummary(BaseModel):
    id: str
    title: str
    status: str
    model: str
    created_at: datetime
    completed_at: datetime | None
    old_filename: str
    new_filename: str
    stats: dict | None
    cost_usd: float
    review_progress: dict  # {"pending": n, "accepted": n, "rejected": n}


class FindingOut(BaseModel):
    id: str
    ordinal: int
    kind: str
    materiality: str
    category: str
    title: str
    explanation: str
    confidence: float
    section: str
    old_text: str
    new_text: str
    old_context: str
    new_context: str
    citations: list[dict]
    injection_suspected: bool
    needs_review: bool
    grounding: str
    model: str
    flags: list[str]
    review_status: str
    review_note: str | None
    reviewed_by: str | None
    reviewed_at: datetime | None


class SecurityFlagOut(BaseModel):
    id: str
    kind: str
    severity: str
    side: str
    text: str
    detail: str
    page: int
    highlights: list[dict]
    patterns: list[str]


class ComparisonDetail(ComparisonSummary):
    workspace_id: str
    doc_type: str
    error: str | None
    usage: dict | None
    old_document: DocumentOut
    new_document: DocumentOut
    findings: list[FindingOut]
    security_flags: list[SecurityFlagOut]
    your_role: Role


class ReviewIn(BaseModel):
    review_status: Literal["pending", "accepted", "rejected"]
    note: str | None = Field(default=None, max_length=2000)


class AskIn(BaseModel):
    question: str = Field(min_length=3, max_length=1000)
    model: str | None = None


class RerunIn(BaseModel):
    model: str
