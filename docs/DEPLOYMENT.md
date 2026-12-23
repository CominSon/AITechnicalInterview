# Развёртывание

## Локальный MVP

### Требования
- Docker или Podman + Compose
- Ключ DeepSeek (опционально; без ключа — mock AI)

### Запуск

См. **[ZAPUSK.md](ZAPUSK.md)** — пошаговая инструкция.

```bash
cp .env.example .env
docker compose up --build
```

| Сервис | URL |
|--------|-----|
| Frontend | http://localhost:5173 |
| Backend | http://localhost:8000 |
| Swagger | http://localhost:8000/docs |
| PostgreSQL | localhost:5432 |

### Без Docker (ручной запуск)

**Backend** (нужны Python 3.11+ и PostgreSQL):

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
# Поднять PostgreSQL, прописать DATABASE_URL в .env
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

**Frontend** (нужны Node.js 20+):

```bash
cd frontend
npm install
export VITE_API_URL=http://localhost:8000
export VITE_WS_URL=ws://localhost:8000
npm run dev
```

---

## Переменные окружения

| Переменная | Описание |
|------------|----------|
| `DATABASE_URL` | URL async SQLAlchemy |
| `DEEPSEEK_API_KEY` | Ключ LLM |
| `DEEPSEEK_BASE_URL` | Базовый URL API |
| `RECORDINGS_DIR` | Папка записей |
| `CORS_ORIGINS` | Origins через запятую |

---

## VPS (текущий прод)

Сейчас приложение уже стоит на VPS:

- домен `aiinterviewmvp.ru`, nginx + Let’s Encrypt
- статика: `/opt/interview/frontend/dist`
- API: systemd `interview-api`, uvicorn `127.0.0.1:8000`, один воркер
- основная БД: SQLite `/opt/interview/data/interview.db`
- SQL runner: PostgreSQL, БД `code_runner`
- записи: `/opt/interview/recordings`
- секреты: `/opt/interview/.env`

Машина: 2 vCPU, ~2 ГБ RAM, swap 2 ГБ, диск 38 ГБ. Для MVP этого достаточно на 1–2 параллельных интервью.

### Возможное развитие

1. Больше RAM/CPU, вынести записи в S3.
2. Основную БД перевести на PostgreSQL.
3. Несколько реплик API + Redis для WebSocket.
4. Отдельный sandbox для прогона кода.

### Схема на VPS

```
Интернет → nginx (TLS) → статика frontend + прокси /api, /ws → FastAPI
                       → SQLite (интервью)
                       → PostgreSQL code_runner (SQL кандидата)
                       → диск для записей
```
