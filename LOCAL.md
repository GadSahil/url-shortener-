# Локальний запуск (без акаунта AWS)

Сервіс запускається на вашому комп'ютері офіційними інструментами AWS:
- **AWS SAM CLI** (`sam local start-api`) емулює API Gateway і запускає Lambda в Docker-контейнері
  з тим самим середовищем Python 3.13, що й у хмарі;
- **DynamoDB Local** — офіційна локальна версія DynamoDB від AWS (Docker-образ `amazon/dynamodb-local`).

Код і шаблон `template.yaml` ті самі, що й для хмари. Акаунт AWS не потрібен.

## 1. Встановіть (один раз)

| Що | Windows | macOS |
|---|---|---|
| Docker Desktop | https://www.docker.com/products/docker-desktop | те саме |
| Python 3 | https://www.python.org/downloads (✔ Add to PATH) | `brew install python` |
| AWS SAM CLI | MSI-інсталятор: https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/install-sam-cli.html | `brew install aws-sam-cli` |
| boto3 | `pip install boto3` | `pip3 install boto3` |

Запустіть **Docker Desktop** і дочекайтесь статусу *Engine running*.
Перевірка в терміналі: `docker --version` і `sam --version`.

## 2. Запуск

Відкрийте термінал (Windows: PowerShell) у папці `url-shortener`:

```bash
# 1) мережа і локальна DynamoDB
docker network create sam-local
docker run -d --name dynamodb-local --network sam-local -p 8000:8000 amazon/dynamodb-local

# 2) таблиця links
python local/create_table.py          # macOS: python3

# 3) API Gateway + Lambda
sam local start-api --env-vars local/env.json --docker-network sam-local
```

Коли з'явиться `Running on http://127.0.0.1:3000` — відкрийте **http://127.0.0.1:3000** у браузері.
Перший запит виконується 10–30 с (завантажується образ Lambda), далі швидко.

## 3. Перевірка і скріншоти для звіту

У **другому** вікні терміналу:

```bash
# створити посилання
curl -X POST http://127.0.0.1:3000/shorten -H "Content-Type: application/json" -d "{\"url\":\"https://dteu.kyiv.ua\",\"alias\":\"dteu\"}"

# редирект (побачите 301 і Location)
curl -i http://127.0.0.1:3000/dteu

# статистика
curl http://127.0.0.1:3000/stats/dteu

# вміст таблиці DynamoDB
python local/show_table.py
```

У Windows PowerShell замість `curl` пишіть `curl.exe`.

Що сфотографувати:
- **Рис. 2** — термінал із `sam local start-api` (видно маршрути і `Running on http://127.0.0.1:3000`);
- **Рис. 3** — сторінка http://127.0.0.1:3000 зі створеним коротким посиланням;
- **Рис. 4** — вивід `python local/show_table.py` або відповідь `/stats/dteu`.

## 4. Зупинка

`Ctrl+C` у вікні з `sam local`, потім:
```bash
docker rm -f dynamodb-local
docker network rm sam-local
```

## Якщо щось не працює

- **`Cannot connect to the Docker daemon`** — не запущено Docker Desktop.
- **`network sam-local already exists`** / **`name dynamodb-local is already in use`** — вже створено, йдіть далі
  (або `docker start dynamodb-local`).
- **Помилка про архітектуру arm64 / exec format error** — у `template.yaml` замініть `Architectures: [arm64]`
  на `Architectures: [x86_64]`.
- **`ResourceNotFoundException`** — не створено таблицю: виконайте `python local/create_table.py`.
