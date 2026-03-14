"""Pydantic models for URL operations."""

from pydantic import BaseModel, AnyHttpUrl


class UrlCreate(BaseModel):
    """Request payload for URL creation."""

    url: AnyHttpUrl


class UrlCreated(BaseModel):
    """Response model for URL creation."""

    short_code: str
    short_url: str


class UrlInfo(BaseModel):
    """Response model for URL details."""

    original_url: str
    short_code: str
    created_at: str
    redirect_count: int
