"""Service layer for URL operations."""

import secrets
from datetime import datetime, timezone
from typing import Any

from app.config import settings
from app.db.dynamo import DynamoDBClient
from app.models.url import UrlCreate, UrlCreated, UrlInfo

ALPHABET = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"


class UrlService:
    """Encapsulates URL business logic and DynamoDB access."""

    def __init__(self) -> None:
        self._db = DynamoDBClient()
        self._base_url = settings.BASE_URL.rstrip("/")

    def create_url(self, payload: UrlCreate) -> UrlCreated:
        """Create a new URL mapping and return its short details."""
        short_code = self._generate_short_code()
        now = datetime.now(timezone.utc)

        item = {
            "short_code": short_code,
            "original_url": str(payload.url),
            "created_at": now.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z",
            "redirect_count": 0,
        }
        self._db.put_item(item)

        return UrlCreated(
            short_code=short_code,
            short_url=f"{self._base_url}/{short_code}",
        )

    def get_url(self, short_code: str) -> UrlInfo | None:
        """Get a URL record by short code."""
        item = self._db.get_item(short_code)
        if not item:
            return None
        return self._to_url_info(item)

    def get_original_url(self, short_code: str) -> str | None:
        """Get the original URL for redirects."""
        item = self._db.get_item(short_code)
        if not item:
            return None
        return item.get("original_url")

    def increment_redirect_count(self, short_code: str) -> None:
        """Increment redirect count for the short code."""
        self._db.increment_redirect_count(short_code)

    def delete_url(self, short_code: str) -> bool:
        """Delete a URL mapping by short code."""
        item = self._db.get_item(short_code)
        if not item:
            return False
        self._db.delete_item(short_code)
        return True

    def _generate_short_code(self) -> str:
        """Generate a unique short code."""
        for _ in range(5):
            code = "".join(secrets.choice(ALPHABET) for _ in range(6))
            if not self._db.get_item(code):
                return code
        raise RuntimeError("Failed to generate unique short code")

    @staticmethod
    def _to_url_info(item: dict[str, Any]) -> UrlInfo:
        """Convert DynamoDB item to UrlInfo model."""
        return UrlInfo(
            original_url=item["original_url"],
            short_code=item["short_code"],
            created_at=item["created_at"],
            redirect_count=int(item.get("redirect_count", 0)),
        )
