import logging
import time

from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .config import settings

log = logging.getLogger("nimbus")

_connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}
engine = create_engine(settings.database_url, pool_pre_ping=True, connect_args=_connect_args)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db(retries: int = 30) -> None:
    """Ждёт, пока база поднимется, и создаёт таблицы."""
    from . import models  # noqa: F401  регистрирует модели

    if settings.database_url.startswith("sqlite"):
        settings.media_dir.parent.mkdir(parents=True, exist_ok=True)

    for attempt in range(1, retries + 1):
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            break
        except Exception as exc:  # база ещё стартует
            log.warning("База недоступна (%s/%s): %s", attempt, retries, exc)
            time.sleep(2)
    else:
        raise RuntimeError("Не удалось подключиться к базе данных")

    Base.metadata.create_all(engine)
