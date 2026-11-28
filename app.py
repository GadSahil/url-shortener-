"""
URL Shortener — AWS Lambda handler (Python 3.13).

Маршрути (Amazon API Gateway HTTP API, payload v2.0):
    GET  /               -> HTML-сторінка з формою
    POST /shorten        -> створити коротке посилання
    GET  /{code}         -> 301-редирект на оригінальний URL (+ лічильник переходів)
    GET  /stats/{code}   -> статистика посилання (JSON)

Сховище: Amazon DynamoDB, ключ — code.
"""
import json
import os
import re
import secrets
import string
import time
from urllib.parse import urlparse

import boto3
from botocore.exceptions import ClientError

TABLE_NAME = os.environ.get("TABLE_NAME", "links")
CODE_LENGTH = 7
ALPHABET = string.ascii_letters + string.digits  # 62 символи -> 62^7 ≈ 3.5 трлн кодів
ALIAS_RE = re.compile(r"^[A-Za-z0-9_-]{3,32}$")
RESERVED = {"shorten", "stats", "favicon.ico"}
MAX_URL_LENGTH = 2048
MAX_TTL_DAYS = 365

_table = None


def table():
    """Ліниве створення клієнта DynamoDB (перевикористовується між викликами Lambda)."""
    global _table
    if _table is None:
        endpoint = os.environ.get("DYNAMODB_ENDPOINT")
        if endpoint:  # локальний запуск: DynamoDB Local у Docker
            res = boto3.resource(
                "dynamodb", endpoint_url=endpoint, region_name="eu-central-1",
                aws_access_key_id="local", aws_secret_access_key="local",
            )
        else:
            res = boto3.resource("dynamodb")
        _table = res.Table(TABLE_NAME)
    return _table


# ---------- допоміжні функції ----------

def response(status, body=None, headers=None):
    h = {"Content-Type": "application/json; charset=utf-8"}
    if headers:
        h.update(headers)
    return {
        "statusCode": status,
        "headers": h,
        "body": json.dumps(body, ensure_ascii=False) if body is not None else "",
    }


def error(status, message):
    return response(status, {"error": message})


def is_valid_url(url):
    if not isinstance(url, str) or len(url) > MAX_URL_LENGTH:
        return False
    parsed = urlparse(url)
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)


def generate_code():
    return "".join(secrets.choice(ALPHABET) for _ in range(CODE_LENGTH))


def base_url(event):
    headers = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
    host = headers.get("host") or event.get("requestContext", {}).get("domainName", "localhost")
    proto = headers.get("x-forwarded-proto", "https")
    return f"{proto}://{host}"


def is_expired(item):
    exp = item.get("expires_at")
    return exp is not None and int(exp) < int(time.time())


# ---------- обробники маршрутів ----------

def create_link(event):
    try:
        data = json.loads(event.get("body") or "{}")
    except json.JSONDecodeError:
        return error(400, "Тіло запиту має бути JSON")

    url = (data.get("url") or "").strip()
    if not is_valid_url(url):
        return error(400, "Некоректний URL (потрібен http:// або https://)")

    alias = data.get("alias")
    if alias is not None and (not ALIAS_RE.match(str(alias)) or alias.lower() in RESERVED):
        return error(400, "Аліас: 3–32 символи, латиниця, цифри, '-' або '_'")

    ttl_days = data.get("ttl_days")
    if ttl_days is not None:
        if not isinstance(ttl_days, int) or not 1 <= ttl_days <= MAX_TTL_DAYS:
            return error(400, f"ttl_days має бути цілим числом від 1 до {MAX_TTL_DAYS}")

    now = int(time.time())
    item = {"url": url, "created_at": now, "clicks": 0}
    if ttl_days:
        item["expires_at"] = now + ttl_days * 86400

    # Умовний запис гарантує, що існуючий код не буде перезаписано.
    attempts = 1 if alias else 5
    for _ in range(attempts):
        code = alias or generate_code()
        try:
            table().put_item(
                Item={"code": code, **item},
                ConditionExpression="attribute_not_exists(code)",
            )
            break
        except ClientError as e:
            if e.response["Error"]["Code"] != "ConditionalCheckFailedException":
                raise
    else:
        if alias:
            return error(409, "Такий аліас уже зайнятий")
        return error(500, "Не вдалося згенерувати унікальний код, спробуйте ще раз")

    body = {"code": code, "short_url": f"{base_url(event)}/{code}", "url": url}
    if "expires_at" in item:
        body["expires_at"] = item["expires_at"]
    return response(201, body)


def redirect(code):
    # Один атомарний запит: збільшити лічильник і отримати URL.
    try:
        result = table().update_item(
            Key={"code": code},
            UpdateExpression="ADD clicks :one SET last_click_at = :now",
            ConditionExpression="attribute_exists(code)",
            ExpressionAttributeValues={":one": 1, ":now": int(time.time())},
            ReturnValues="ALL_NEW",
        )
    except ClientError as e:
        if e.response["Error"]["Code"] == "ConditionalCheckFailedException":
            return error(404, "Посилання не знайдено")
        raise

    item = result["Attributes"]
    if is_expired(item):  # TTL у DynamoDB видаляє записи із затримкою
        return error(410, "Термін дії посилання минув")
    return response(301, headers={"Location": item["url"], "Cache-Control": "no-store"})


def stats(code):
    item = table().get_item(Key={"code": code}).get("Item")
    if not item:
        return error(404, "Посилання не знайдено")
    return response(200, {
        "code": code,
        "url": item["url"],
        "clicks": int(item.get("clicks", 0)),
        "created_at": int(item["created_at"]),
        "last_click_at": int(item["last_click_at"]) if "last_click_at" in item else None,
        "expires_at": int(item["expires_at"]) if "expires_at" in item else None,
        "expired": is_expired(item),
    })


def home():
    with open(os.path.join(os.path.dirname(__file__), "index.html"), encoding="utf-8") as f:
        html = f.read()
    return {
        "statusCode": 200,
        "headers": {"Content-Type": "text/html; charset=utf-8"},
        "body": html,
    }


# ---------- точка входу Lambda ----------

def handler(event, context):
    method = event.get("requestContext", {}).get("http", {}).get("method", "GET")
    path = event.get("rawPath", "/")
    params = event.get("pathParameters") or {}

    print(json.dumps({"method": method, "path": path}))  # структурований лог для CloudWatch

    try:
        if method == "GET" and path == "/":
            return home()
        if method == "POST" and path == "/shorten":
            return create_link(event)
        if method == "GET" and path.startswith("/stats/") and "code" in params:
            return stats(params["code"])
        if method == "GET" and "code" in params:
            return redirect(params["code"])
        return error(404, "Маршрут не знайдено")
    except Exception as e:  # noqa: BLE001
        print(json.dumps({"level": "ERROR", "error": repr(e)}))
        return error(500, "Внутрішня помилка сервера")
