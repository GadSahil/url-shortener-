"""Створює таблицю links у DynamoDB Local (http://localhost:8000)."""
import boto3

db = boto3.client(
    "dynamodb", endpoint_url="http://localhost:8000", region_name="eu-central-1",
    aws_access_key_id="local", aws_secret_access_key="local",
)

if "links" in db.list_tables()["TableNames"]:
    print("Таблиця links вже існує")
else:
    db.create_table(
        TableName="links",
        KeySchema=[{"AttributeName": "code", "KeyType": "HASH"}],
        AttributeDefinitions=[{"AttributeName": "code", "AttributeType": "S"}],
        BillingMode="PAY_PER_REQUEST",
    )
    print("Таблицю links створено")
