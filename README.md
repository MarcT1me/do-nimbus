# Nimbus Photos

Простое облачное хранилище фотографий: регистрация, загрузка (в том числе перетаскиванием), лента по датам,
избранное, корзина с восстановлением и скачивание оригиналов.

**Стек:** Python 3.12 · FastAPI · PostgreSQL · Docker / Docker Compose · nginx (шлюз) · GitHub Actions

## Архитектура

```
 браузер ──► nginx-шлюз (репозиторий landing, порт 80)
               │  /            → статичная главная страница
               │  /photos/...  → photos-app:8000      (сеть docker "web")
               ▼
          ┌──────────── docker compose (этот репозиторий) ────────────┐
          │  app  (FastAPI, uvicorn)  ──►  db (postgres:16)            │
          │   └─ volume media: оригиналы и миниатюры                  │
          └────────────────────────────────────────────────────────────┘
```

* Наружу порт публикует только шлюз. Приложение подключено к общей сети `web` под именем `photos-app`,
  а база доступна только во внутренней сети `internal`.
* Файлы лежат в Docker volume `media`, данные БД — в volume `pgdata`. Пересоздание контейнеров их не удаляет.
* Приложение работает под префиксом `/photos` (переменная `BASE_PATH`).

## CI/CD (`.github/workflows/ci-cd.yml`)

На каждый push в `main`:

1. **test**: `pytest` (на SQLite, без внешних сервисов).
2. **build**: собирается Docker-образ и публикуется в GitHub Container Registry
   с тегами `ghcr.io/<owner>/<repo>:latest` и `:<sha>`.
3. **deploy**: на сервер копируются `docker-compose.yml` и `deploy.sh`, затем `deploy.sh` выполняет
   `docker compose pull` → `up -d` и ждёт healthcheck.

Pull request запускает только тесты.

### Настройка репозитория на GitHub

**Settings → Secrets and variables → Actions**

| Тип      | Имя           | Значение                                                |
|----------|---------------|---------------------------------------------------------|
| Secret   | `SSH_HOST`    | IP или адрес сервера                                    |
| Secret   | `SSH_USER`    | пользователь (должен входить в группу `docker`)         |
| Secret   | `SSH_KEY`     | приватный SSH-ключ (публичный — в `~/.ssh/authorized_keys`) |
| Secret   | `SSH_PORT`    | *(необязательно)* порт SSH, по умолчанию 22             |
| Variable | `DEPLOY_PATH` | *(необязательно)* папка на сервере, по умолчанию `/opt/nimbus-photos` |
| Variable | `DEPLOY_MODE` | *(необязательно)* `self-hosted`, см. ниже                |

**Сервер в закрытой сети** (университетская VM, до которой GitHub не достучится по SSH): на сервере
ставится [self-hosted runner](https://docs.github.com/actions/hosting-your-own-runners)
(Settings → Actions → Runners → New self-hosted runner), а в Variables задаётся `DEPLOY_MODE=self-hosted`.
Тогда деплой выполняется прямо на сервере, SSH-секреты не нужны. Серверу нужен выход в интернет к `ghcr.io`.

### Первый деплой

На сервере нужны только Docker и Compose v2. Файл `.env` с паролем БД и `SECRET_KEY`
`deploy.sh` при первом запуске создаёт сам, со случайными значениями. Чтобы задать свои,
положите `.env` (см. `.env.example`) в `DEPLOY_PATH` заранее.

Сначала задеплойте шлюз (репозиторий landing), потом этот проект. Порядок не критичен:
шлюз показывает страницу «503», пока проект не поднят.

## Локальный запуск

```bash
docker network create web                 # один раз
cp .env.example .env                      # и поменять значения
docker compose up -d --build
# вместе со шлюзом: в папке landing  →  docker compose up -d --build
# открыть http://localhost/photos/
```

Без Docker, для разработки:

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
pytest
BASE_PATH=/photos uvicorn app.main:app --reload   # http://localhost:8000/photos/ (SQLite в ./data)
```

## Полезные команды на сервере

```bash
cd /opt/nimbus-photos
docker compose ps
docker compose logs -f app
docker compose exec db psql -U nimbus nimbus -c "select id, username, created_at from users;"
```
