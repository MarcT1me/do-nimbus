import os
from pathlib import Path


class Settings:
    # Префикс, под которым приложение доступно через nginx-шлюз (site/photos/...)
    base_path: str = os.getenv("BASE_PATH", "/photos").rstrip("/")
    database_url: str = os.getenv("DATABASE_URL", "sqlite:///./data/nimbus.db")
    secret_key: str = os.getenv("SECRET_KEY", "dev-secret-change-me")
    media_dir: Path = Path(os.getenv("MEDIA_DIR", "./data/media"))
    trash_days: int = int(os.getenv("TRASH_DAYS", "30"))
    max_upload_mb: int = int(os.getenv("MAX_UPLOAD_MB", "50"))
    secure_cookies: bool = os.getenv("SECURE_COOKIES", "false").lower() == "true"


settings = Settings()
