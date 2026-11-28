# Serverless URL Shortener на AWS

Сервіс скорочення посилань на безсерверній (serverless) архітектурі AWS.
Мова: Python 3.13. Розгортання: AWS SAM (Infrastructure as Code).

## Архітектура

```
 Користувач (браузер / curl)
          │  HTTPS
          ▼
 ┌─────────────────────┐
 │ Amazon API Gateway  │  HTTP API, throttling 10 rps
 │      (HTTP API)     │
 └─────────┬───────────┘
           │  виклик
           ▼
 ┌─────────────────────┐        ┌──────────────────────┐
 │    AWS Lambda       │──────▶ │   Amazon DynamoDB    │
 │  Python 3.13, arm64 │ ◀───── │  таблиця links (TTL) │
 └─────────┬───────────┘        └──────────────────────┘
           │ логи
           ▼
 ┌─────────────────────┐
 │ Amazon CloudWatch   │  логи (зберігаються 7 днів), метрики
 └─────────────────────┘
```

| Сервіс | Роль |
|---|---|
| API Gateway (HTTP API) | Приймає HTTPS-запити, маршрутизує, обмежує частоту запитів |
| Lambda | Бізнес-логіка: генерація коду, редирект, статистика |
| DynamoDB | NoSQL-сховище посилань; TTL автоматично видаляє прострочені записи |
| IAM | Lambda має доступ **лише** до своєї таблиці (принцип найменших привілеїв) |
| CloudWatch | Логи та метрики (кількість викликів, помилки, тривалість) |
| CloudFormation / SAM | Уся інфраструктура описана кодом у `template.yaml` |

## API

| Метод | Шлях | Опис |
|---|---|---|
| GET | `/` | Веб-сторінка з формою |
| POST | `/shorten` | Створити посилання. Тіло: `{"url": "...", "alias": "необов.", "ttl_days": 7}` |
| GET | `/{code}` | Редирект 301 на оригінал, +1 до лічильника |
| GET | `/stats/{code}` | Статистика: кількість переходів, дати |

Коди відповідей: `201` створено, `301` редирект, `400` некоректні дані, `404` не знайдено,
`409` аліас зайнятий, `410` термін дії минув.

## Структура проєкту

```
url-shortener/
├── template.yaml        # інфраструктура (SAM / CloudFormation)
├── src/
│   ├── app.py           # код Lambda
│   └── index.html       # веб-інтерфейс
└── tests/
    └── test_app.py      # юніт-тести (DynamoDB емулюється через moto)
```

---

## Розгортання (найпростіше — через AWS CloudShell, нічого не треба ставити)

### 1. Акаунт і захист від витрат
1. Зареєструйся на https://aws.amazon.com → обери **Free plan**.
2. Увімкни MFA для root-акаунта (Security credentials → Assign MFA).
3. **Billing and Cost Management → Budgets → Create budget → Zero spend budget** —
   прийде лист, якщо витрати стануть більшими за $0.01.
4. Справа вгорі обери регіон, напр. **Europe (Frankfurt) eu-central-1**.

### 2. Відкрий CloudShell
Іконка терміналу `>_` у верхній панелі консолі AWS. Там уже є Python, AWS CLI і SAM CLI.

### 3. Завантаж проєкт
**Actions → Upload file** → обери `url-shortener.zip`, потім:
```bash
unzip url-shortener.zip && cd url-shortener
```

### 4. Збери та розгорни
```bash
sam build
sam deploy --guided
```
Відповіді на питання майстра:
- Stack Name: `url-shortener`
- AWS Region: `eu-central-1`
- Confirm changes before deploy: `y`
- Allow SAM CLI IAM role creation: `y`
- Disable rollback: `n`
- ShortenerFunction has no authentication. Is this okay?: `y` (×4, це публічний сервіс)
- Save arguments to configuration file: `y` (далі достатньо просто `sam deploy`)

Через 1–2 хв у блоці **Outputs** з'явиться `ApiUrl`, наприклад
`https://abc123.execute-api.eu-central-1.amazonaws.com/` — відкрий у браузері.

### 5. Перевірка з терміналу
```bash
API=https://abc123.execute-api.eu-central-1.amazonaws.com   # свій ApiUrl без "/" в кінці

curl -X POST $API/shorten -H "Content-Type: application/json" \
     -d '{"url":"https://dteu.kyiv.ua","alias":"dteu","ttl_days":30}'

curl -I $API/dteu            # побачиш 301 і Location
curl $API/stats/dteu         # статистика
```

### 6. Логи
```bash
sam logs --stack-name url-shortener --tail
```
або в консолі: **CloudWatch → Log groups → /aws/lambda/url-shortener-...**

### 7. Видалення після захисту (щоб нічого не списувалось)
```bash
sam delete --stack-name url-shortener
```

---

## Локальні тести (необов'язково)
```bash
pip install boto3 "moto[dynamodb]" pytest
pytest -q
```
16 тестів: створення, редирект, лічильник, валідація URL і аліасів, конфлікти, TTL, 404.

## Вартість
- **Lambda**: Always Free — 1 млн запитів і 400 000 ГБ·с на місяць.
- **DynamoDB**: Always Free — 25 ГБ і 25 одиниць читання/запису (у шаблоні 5/5).
- **API Gateway HTTP API**: ≈ $1 за 1 млн запитів, покривається кредитами Free Tier.
- **CloudWatch Logs**: 5 ГБ на місяць безкоштовно; логи зберігаються 7 днів.

Для навчального проєкту витрати фактично $0.
Точний розрахунок можна зробити в **AWS Pricing Calculator** (https://calculator.aws).

## Ідеї для пояснювальної записки
1. **Вступ**: хмарні обчислення, моделі IaaS/PaaS/FaaS, переваги serverless.
2. **Архітектура**: схема вище, обґрунтування вибору сервісів (DynamoDB проти RDS, Lambda проти EC2).
3. **Реалізація**: генерація коду (`secrets`, 62⁷ ≈ 3,5 трлн комбінацій), умовний запис
   `attribute_not_exists` проти колізій, атомарний лічильник `ADD clicks :one`.
4. **Безпека**: IAM least privilege, HTTPS, валідація вводу (лише http/https, ліміт довжини),
   throttling на API, MFA, бюджети.
5. **Масштабованість**: автоматичне масштабування Lambda, DynamoDB key-value доступ O(1).
6. **Infrastructure as Code**: розгортання однією командою, відтворюваність.
7. **Тестування**: юніт-тести з moto.
8. **Економіка**: розрахунок вартості для 1 тис. / 1 млн / 100 млн переходів на місяць.
9. **Можливі покращення**: власний домен (Route 53 + ACM), CloudFront-кеш редиректів,
   QR-коди, авторизація через Amazon Cognito, CI/CD через GitHub Actions.
