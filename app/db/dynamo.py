"""DynamoDB client helpers."""

from typing import Any

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from app.config import settings

class DynamoDBClient:
    """Thin wrapper around DynamoDB table operations."""

    def __init__(self) -> None:
        resource_kwargs: dict[str, Any] = {"region_name": settings.AWS_REGION}
        if settings.DYNAMODB_ENDPOINT_URL:
            resource_kwargs["endpoint_url"] = settings.DYNAMODB_ENDPOINT_URL

        self._table = boto3.resource("dynamodb", **resource_kwargs).Table(
            settings.DYNAMODB_TABLE_NAME
        )

    def get_item(self, short_code: str) -> dict[str, Any] | None:
        """Fetch a single item by short code."""
        response = self._table.get_item(Key={"short_code": short_code})
        return response.get("Item")

    def put_item(self, item: dict[str, Any]) -> None:
        """Put a new item into the table."""
        self._table.put_item(Item=item)

    def delete_item(self, short_code: str) -> None:
        """Delete an item by short code."""
        self._table.delete_item(Key={"short_code": short_code})

    def increment_redirect_count(self, short_code: str) -> None:
        """Increment the redirect count for a short code."""
        self._table.update_item(
            Key={"short_code": short_code},
            UpdateExpression="ADD redirect_count :inc",
            ExpressionAttributeValues={":inc": 1},
        )

    def is_healthy(self) -> bool:
        """Check if DynamoDB table is reachable."""
        try:
            self._table.load()
            return True
        except (ClientError, BotoCoreError):
            return False
