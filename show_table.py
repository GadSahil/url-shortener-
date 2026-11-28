"""Виводить вміст таблиці links з DynamoDB Local (для скріншота у звіт)."""
from datetime import datetime

import boto3

table = boto3.resource(
    "dynamodb", endpoint_url="http://localhost:8000", region_name="eu-central-1",
    aws_access_key_id="local", aws_secret_access_key="local",
).Table("links")

items = sorted(table.scan()["Items"], key=lambda i: i["created_at"])
print(f"{'code':<12}{'clicks':>7}  {'created':<20}url")
print("-" * 80)
for i in items:
    created = datetime.fromtimestamp(int(i["created_at"])).strftime("%Y-%m-%d %H:%M:%S")
    print(f"{i['code']:<12}{int(i.get('clicks', 0)):>7}  {created:<20}{i['url']}")
print(f"\nУсього записів: {len(items)}")
