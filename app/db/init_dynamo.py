"""Initialize DynamoDB table for local development."""

import time

import boto3

from app.config import settings


def _table_exists(client, table_name: str) -> bool:
    try:
        client.describe_table(TableName=table_name)
        return True
    except client.exceptions.ResourceNotFoundException:
        return False


def _create_table(client, table_name: str) -> None:
    client.create_table(
        TableName=table_name,
        AttributeDefinitions=[{"AttributeName": "short_code", "AttributeType": "S"}],
        KeySchema=[{"AttributeName": "short_code", "KeyType": "HASH"}],
        BillingMode="PAY_PER_REQUEST",
    )


def _wait_for_active(client, table_name: str) -> None:
    waiter = client.get_waiter("table_exists")
    waiter.wait(TableName=table_name)

    for _ in range(30):
        status = client.describe_table(TableName=table_name)["Table"]["TableStatus"]
        if status == "ACTIVE":
            return
        time.sleep(1)


def main() -> None:
    endpoint_url = settings.DYNAMODB_ENDPOINT_URL
    if not endpoint_url:
        raise SystemExit("DYNAMODB_ENDPOINT_URL is required for local init")

    client = boto3.client("dynamodb", region_name=settings.AWS_REGION, endpoint_url=endpoint_url)
    table_name = settings.DYNAMODB_TABLE_NAME

    if not _table_exists(client, table_name):
        _create_table(client, table_name)
        _wait_for_active(client, table_name)


if __name__ == "__main__":
    main()
