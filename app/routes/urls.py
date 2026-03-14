"""URL routing endpoints."""

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import RedirectResponse

from app.config import settings
from app.middleware.limiter import limiter
from app.models.url import UrlCreate, UrlCreated, UrlInfo
from app.services.url_service import UrlService

router = APIRouter()
service = UrlService()

NOT_FOUND_DETAIL = "Short code not found"


@router.post("/urls", response_model=UrlCreated, status_code=201)
@limiter.limit(settings.RATE_LIMIT_CREATE)
def create_url(payload: UrlCreate, request: Request) -> UrlCreated:
    """Create a new shortened URL."""
    return service.create_url(payload)


@router.get("/urls/{short_code}", response_model=UrlInfo)
def get_url(short_code: str) -> UrlInfo:
    """Fetch URL details by short code."""
    record = service.get_url(short_code)
    if record is None:
        raise HTTPException(status_code=404, detail=NOT_FOUND_DETAIL)
    return record


@router.delete("/urls/{short_code}", status_code=204)
def delete_url(short_code: str) -> None:
    """Delete a URL record."""
    deleted = service.delete_url(short_code)
    if not deleted:
        raise HTTPException(status_code=404, detail=NOT_FOUND_DETAIL)


@router.get("/{short_code}")
def redirect(short_code: str) -> RedirectResponse:
    """Redirect to the original URL and increment redirect count."""
    original_url = service.get_original_url(short_code)
    if original_url is None:
        raise HTTPException(status_code=404, detail=NOT_FOUND_DETAIL)
    service.increment_redirect_count(short_code)
    return RedirectResponse(url=str(original_url), status_code=302)
