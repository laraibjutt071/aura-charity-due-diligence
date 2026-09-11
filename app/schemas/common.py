"""Shared Pydantic response schemas."""
from typing import Optional

from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: str
    service: str


class LLMHealthResponse(BaseModel):
    configured: bool
    model: str
    detail: str
    live_check: Optional[bool] = None
    live_detail: Optional[str] = None


class ErrorResponse(BaseModel):
    error: str
    message: str
