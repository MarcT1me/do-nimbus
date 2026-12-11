import logging
import os
import re
from collections import OrderedDict
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, FastAPI, File, Form, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session
from starlette.middleware.sessions import SessionMiddleware

from . import storage
from .config import settings
from .db import get_db, init_db
from .models import Photo, User, utcnow
from .security import hash_password, verify_password

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("nimbus")

BASE = settings.base_path
HERE = Path(__file__).parent
TZ = ZoneInfo(os.getenv("TZ", "Europe/Moscow"))
USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,32}$")
MONTHS = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля",
          "августа", "сентября", "октября", "ноября", "декабря"]
VERSION = "1.0.0"


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings.media_dir.mkdir(parents=True, exist_ok=True)
    init_db()
    log.info("Nimbus Photos запущен, префикс %s", BASE or "/")
    yield


app = FastAPI(title="Nimbus Photos", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(
    SessionMiddleware,
    secret_key=settings.secret_key,
    session_cookie="nimbus_session",
    max_age=60 * 60 * 24 * 30,
    same_site="lax",
    https_only=settings.secure_cookies,
    path=BASE or "/",
)
app.mount(f"{BASE}/static", StaticFiles(directory=HERE / "static"), name="static")

templates = Jinja2Templates(directory=HERE / "templates")
templates.env.globals.update(base=BASE, version=VERSION)
router = APIRouter()


# ---------------------------------------------------------------- helpers ---

class LoginRequired(Exception):
    pass


@app.exception_handler(LoginRequired)
async def _login_required(request: Request, _: LoginRequired):
    if request.url.path.startswith(f"{BASE}/api/"):
        return JSONResponse({"detail": "Требуется вход"}, status_code=401)
    return RedirectResponse(f"{BASE}/login", status_code=303)


def optional_user(request: Request, db: Session = Depends(get_db)) -> User | None:
    uid = request.session.get("uid")
    return db.get(User, uid) if uid else None


def current_user(user: User | None = Depends(optional_user)) -> User:
    if user is None:
        raise LoginRequired()
    return user


def own_photo(db: Session, user: User, photo_id: int) -> Photo | None:
    photo = db.get(Photo, photo_id)
    return photo if photo and photo.user_id == user.id else None


def human_size(n: int) -> str:
    for unit in ("Б", "КБ", "МБ", "ГБ"):
        if n < 1024 or unit == "ГБ":
            return f"{n:.0f} {unit}" if unit == "Б" else f"{n:.1f} {unit}".replace(".", ",")
        n /= 1024
    return str(n)


templates.env.filters["size"] = human_size


def day_label(d) -> str:
    today = datetime.now(TZ).date()
    if d == today:
        return "Сегодня"
    if d == today - timedelta(days=1):
        return "Вчера"
    label = f"{d.day} {MONTHS[d.month - 1]}"
    return label if d.year == today.year else f"{label} {d.year}"


def group_by_day(photos: list[Photo]) -> list[tuple[str, list[Photo]]]:
    groups: "OrderedDict[str, list[Photo]]" = OrderedDict()
    for p in photos:
        created = p.created_at if p.created_at.tzinfo else p.created_at.replace(tzinfo=timezone.utc)
        groups.setdefault(day_label(created.astimezone(TZ).date()), []).append(p)
    return list(groups.items())


def purge_old_trash(db: Session, user: User) -> None:
    border = utcnow() - timedelta(days=settings.trash_days)
    old = db.scalars(select(Photo).where(Photo.user_id == user.id, Photo.deleted_at.is_not(None),
                                         Photo.deleted_at < border)).all()
    for p in old:
        storage.delete_files(p.user_id, p.key, p.ext)
        db.delete(p)
    if old:
        db.commit()


def stats(db: Session, user: User) -> dict:
    total, used = db.execute(
        select(func.count(Photo.id), func.coalesce(func.sum(Photo.size), 0)).where(Photo.user_id == user.id)
    ).one()
    fav = db.scalar(select(func.count(Photo.id)).where(
        Photo.user_id == user.id, Photo.favorite.is_(True), Photo.deleted_at.is_(None)))
    trash = db.scalar(select(func.count(Photo.id)).where(Photo.user_id == user.id, Photo.deleted_at.is_not(None)))
    return {"total": total - trash, "used": used, "favorites": fav, "trash": trash}


# ------------------------------------------------------------------ pages ---

VIEWS = {
    "all": ("Фотографии", "Здесь пока пусто", "Перетащите фотографии в окно или нажмите «Загрузить»."),
    "favorites": ("Избранное", "Нет избранных фото", "Отмечайте фотографии звёздочкой, и они появятся здесь."),
    "trash": ("Корзина", "Корзина пуста", f"Удалённые фото хранятся здесь {settings.trash_days} дней."),
}


def render_library(request: Request, db: Session, user: User, view: str):
    purge_old_trash(db, user)
    q = select(Photo).where(Photo.user_id == user.id)
    if view == "trash":
        q = q.where(Photo.deleted_at.is_not(None)).order_by(Photo.deleted_at.desc())
    else:
        q = q.where(Photo.deleted_at.is_(None)).order_by(Photo.created_at.desc(), Photo.id.desc())
        if view == "favorites":
            q = q.where(Photo.favorite.is_(True))
    photos = db.scalars(q).all()
    title, empty_title, empty_text = VIEWS[view]
    return templates.TemplateResponse(request, "library.html", {
        "user": user, "view": view, "title": title, "empty_title": empty_title, "empty_text": empty_text,
        "groups": group_by_day(photos) if view != "trash" else ([("", photos)] if photos else []),
        "count": len(photos), "stats": stats(db, user), "trash_days": settings.trash_days,
    })


@router.get("/")
def library(request: Request, db: Session = Depends(get_db), user: User = Depends(current_user)):
    return render_library(request, db, user, "all")


@router.get("/favorites")
def favorites(request: Request, db: Session = Depends(get_db), user: User = Depends(current_user)):
    return render_library(request, db, user, "favorites")


@router.get("/trash")
def trash(request: Request, db: Session = Depends(get_db), user: User = Depends(current_user)):
    return render_library(request, db, user, "trash")


# ------------------------------------------------------------------- auth ---

def auth_page(request: Request, mode: str, error: str | None = None, username: str = "", status: int = 200):
    return templates.TemplateResponse(request, "auth.html",
                                      {"mode": mode, "error": error, "username": username}, status_code=status)


@router.get("/login")
def login_form(request: Request, user: User | None = Depends(optional_user)):
    if user:
        return RedirectResponse(f"{BASE}/", status_code=303)
    return auth_page(request, "login")


@router.post("/login")
def login(request: Request, username: str = Form(""), password: str = Form(""), db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.username == username.strip().lower()))
    if not user or not verify_password(password, user.password_hash):
        return auth_page(request, "login", "Неверный логин или пароль", username, 400)
    request.session["uid"] = user.id
    return RedirectResponse(f"{BASE}/", status_code=303)


@router.get("/register")
def register_form(request: Request, user: User | None = Depends(optional_user)):
    if user:
        return RedirectResponse(f"{BASE}/", status_code=303)
    return auth_page(request, "register")


@router.post("/register")
def register(request: Request, username: str = Form(""), password: str = Form(""),
             password2: str = Form(""), db: Session = Depends(get_db)):
    username = username.strip().lower()
    error = None
    if not USERNAME_RE.match(username):
        error = "Логин: 3–32 символа, латиница, цифры, точка, дефис или _"
    elif len(password) < 6:
        error = "Пароль должен быть не короче 6 символов"
    elif password != password2:
        error = "Пароли не совпадают"
    elif db.scalar(select(User.id).where(User.username == username)):
        error = "Такой логин уже занят"
    if error:
        return auth_page(request, "register", error, username, 400)
    user = User(username=username, password_hash=hash_password(password))
    db.add(user)
    db.commit()
    request.session["uid"] = user.id
    log.info("Новый пользователь: %s", username)
    return RedirectResponse(f"{BASE}/", status_code=303)


@router.post("/logout")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse(f"{BASE}/login", status_code=303)


# -------------------------------------------------------------------- api ---

@router.post("/api/upload")
async def upload(files: list[UploadFile] = File(...), db: Session = Depends(get_db),
                 user: User = Depends(current_user)):
    uploaded, errors = 0, []
    for f in files:
        try:
            s = await storage.save_upload(user.id, f)
        except storage.UploadError as exc:
            errors.append(f"{f.filename}: {exc}")
            continue
        db.add(Photo(user_id=user.id, key=s.key, ext=s.ext, mime=s.mime, size=s.size,
                     width=s.width, height=s.height, original_name=(f.filename or f"{s.key}.{s.ext}")[:255]))
        uploaded += 1
    db.commit()
    return {"uploaded": uploaded, "errors": errors}


def _photo_or_404(db: Session, user: User, photo_id: int) -> Photo:
    photo = own_photo(db, user, photo_id)
    if photo is None:
        raise NotFound()
    return photo


class NotFound(Exception):
    pass


@app.exception_handler(NotFound)
async def _not_found(_: Request, __: NotFound):
    return JSONResponse({"detail": "Не найдено"}, status_code=404)


@router.post("/api/photos/{photo_id}/favorite")
def toggle_favorite(photo_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    photo = _photo_or_404(db, user, photo_id)
    photo.favorite = not photo.favorite
    db.commit()
    return {"favorite": photo.favorite}


@router.post("/api/photos/{photo_id}/trash")
def move_to_trash(photo_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    photo = _photo_or_404(db, user, photo_id)
    photo.deleted_at = utcnow()
    db.commit()
    return {"ok": True}


@router.post("/api/photos/{photo_id}/restore")
def restore(photo_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    photo = _photo_or_404(db, user, photo_id)
    photo.deleted_at = None
    db.commit()
    return {"ok": True}


@router.post("/api/photos/{photo_id}/purge")
def purge(photo_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    photo = _photo_or_404(db, user, photo_id)
    if photo.deleted_at is None:
        return JSONResponse({"detail": "Сначала переместите фото в корзину"}, status_code=400)
    storage.delete_files(photo.user_id, photo.key, photo.ext)
    db.delete(photo)
    db.commit()
    return {"ok": True}


@router.post("/api/trash/empty")
def empty_trash(db: Session = Depends(get_db), user: User = Depends(current_user)):
    photos = db.scalars(select(Photo).where(Photo.user_id == user.id, Photo.deleted_at.is_not(None))).all()
    for p in photos:
        storage.delete_files(p.user_id, p.key, p.ext)
        db.delete(p)
    db.commit()
    return {"deleted": len(photos)}


# ------------------------------------------------------------------ media ---

PRIVATE_CACHE = {"Cache-Control": "private, max-age=86400"}


@router.get("/media/{photo_id}/thumb")
def thumb(photo_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    photo = _photo_or_404(db, user, photo_id)
    path = storage.thumb_path(photo.user_id, photo.key)
    if not path.exists():
        return Response(status_code=404)
    return FileResponse(path, media_type="image/webp", headers=PRIVATE_CACHE)


@router.get("/media/{photo_id}/full")
def full(photo_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    photo = _photo_or_404(db, user, photo_id)
    path = storage.original_path(photo.user_id, photo.key, photo.ext)
    if not path.exists():
        return Response(status_code=404)
    return FileResponse(path, media_type=photo.mime, headers=PRIVATE_CACHE)


@router.get("/media/{photo_id}/download")
def download(photo_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    photo = _photo_or_404(db, user, photo_id)
    path = storage.original_path(photo.user_id, photo.key, photo.ext)
    if not path.exists():
        return Response(status_code=404)
    return FileResponse(path, media_type=photo.mime, filename=photo.original_name)


# ----------------------------------------------------------------- health ---

@router.get("/healthz")
def healthz(db: Session = Depends(get_db)):
    db.execute(text("SELECT 1"))
    return {"status": "ok", "version": VERSION}


app.include_router(router, prefix=BASE)

if BASE:
    @app.get("/", include_in_schema=False)
    def root_redirect():
        return RedirectResponse(f"{BASE}/")

    @app.get(BASE, include_in_schema=False)
    def base_redirect():
        return RedirectResponse(f"{BASE}/")
