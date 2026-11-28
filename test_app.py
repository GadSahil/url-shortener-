"""Юніт-тести з емуляцією DynamoDB через moto (реальний AWS не потрібен)."""
import json
import os
import sys
import time

import boto3
import pytest
from moto import mock_aws

os.environ.setdefault("AWS_DEFAULT_REGION", "eu-central-1")
os.environ.setdefault("AWS_ACCESS_KEY_ID", "test")
os.environ.setdefault("AWS_SECRET_ACCESS_KEY", "test")
os.environ["TABLE_NAME"] = "links-test"
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import app  # noqa: E402


@pytest.fixture(autouse=True)
def dynamo():
    with mock_aws():
        boto3.resource("dynamodb").create_table(
            TableName="links-test",
            KeySchema=[{"AttributeName": "code", "KeyType": "HASH"}],
            AttributeDefinitions=[{"AttributeName": "code", "AttributeType": "S"}],
            BillingMode="PAY_PER_REQUEST",
        )
        app._table = None
        yield


def ev(method, path, body=None, code=None):
    return {
        "rawPath": path,
        "requestContext": {"http": {"method": method}, "domainName": "abc.execute-api.aws"},
        "pathParameters": {"code": code} if code else None,
        "body": json.dumps(body) if body is not None else None,
    }


def shorten(**body):
    return app.handler(ev("POST", "/shorten", body), None)


def test_create_and_redirect():
    r = shorten(url="https://example.com/a")
    assert r["statusCode"] == 201
    data = json.loads(r["body"])
    assert len(data["code"]) == 7
    assert data["short_url"] == f"https://abc.execute-api.aws/{data['code']}"

    r = app.handler(ev("GET", f"/{data['code']}", code=data["code"]), None)
    assert r["statusCode"] == 301
    assert r["headers"]["Location"] == "https://example.com/a"


def test_clicks_counted():
    code = json.loads(shorten(url="https://example.com")["body"])["code"]
    for _ in range(3):
        app.handler(ev("GET", f"/{code}", code=code), None)
    s = json.loads(app.handler(ev("GET", f"/stats/{code}", code=code), None)["body"])
    assert s["clicks"] == 3
    assert s["last_click_at"] is not None


@pytest.mark.parametrize("url", ["", "ftp://x.com", "not a url", "javascript:alert(1)", "https://" + "a" * 3000])
def test_invalid_url(url):
    assert shorten(url=url)["statusCode"] == 400


def test_alias_and_conflict():
    r = shorten(url="https://example.com", alias="my-link")
    assert json.loads(r["body"])["code"] == "my-link"
    assert shorten(url="https://other.com", alias="my-link")["statusCode"] == 409


@pytest.mark.parametrize("alias", ["ab", "bad alias", "stats", "x" * 40])
def test_bad_alias(alias):
    assert shorten(url="https://example.com", alias=alias)["statusCode"] == 400


def test_not_found():
    assert app.handler(ev("GET", "/nope123", code="nope123"), None)["statusCode"] == 404
    assert app.handler(ev("GET", "/stats/nope123", code="nope123"), None)["statusCode"] == 404


def test_expired():
    code = json.loads(shorten(url="https://example.com", ttl_days=1)["body"])["code"]
    app.table().update_item(
        Key={"code": code},
        UpdateExpression="SET expires_at = :t",
        ExpressionAttributeValues={":t": int(time.time()) - 10},
    )
    assert app.handler(ev("GET", f"/{code}", code=code), None)["statusCode"] == 410


def test_bad_ttl_and_json():
    assert shorten(url="https://example.com", ttl_days=0)["statusCode"] == 400
    bad = ev("POST", "/shorten")
    bad["body"] = "{not json"
    assert app.handler(bad, None)["statusCode"] == 400


def test_home_page():
    r = app.handler(ev("GET", "/"), None)
    assert r["statusCode"] == 200
    assert "text/html" in r["headers"]["Content-Type"]
