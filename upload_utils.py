"""Загрузка файлов для новеллы и карточек."""

import os
import time
from typing import Optional

from flask import current_app, url_for
from werkzeug.utils import secure_filename

ALLOWED_NOVEL_IMAGE_EXT = frozenset({".png", ".jpg", ".jpeg", ".webp", ".gif"})


def _novel_save_upload(subfolder: str, file_storage) -> Optional[str]:
    """Сохранить загруженный файл в static/novel/{subfolder}/; вернуть имя файла или None."""
    if not file_storage or not getattr(file_storage, "filename", None):
        return None
    raw = secure_filename(file_storage.filename)
    if not raw:
        return None
    _, ext = os.path.splitext(raw)
    if ext.lower() not in ALLOWED_NOVEL_IMAGE_EXT:
        return None
    save_dir = os.path.join(current_app.root_path, "static", "novel", subfolder)
    os.makedirs(save_dir, exist_ok=True)
    unique = f"{int(time.time())}_{raw}"
    path = os.path.join(save_dir, unique)
    file_storage.save(path)
    return unique


def _card_save_upload(file_storage) -> Optional[str]:
    """Сохранить загруженный файл в static/cards/; вернуть имя файла или None."""
    if not file_storage or not getattr(file_storage, "filename", None):
        return None
    raw = secure_filename(file_storage.filename)
    if not raw:
        return None
    _, ext = os.path.splitext(raw)
    if ext.lower() not in ALLOWED_NOVEL_IMAGE_EXT:
        return None
    save_dir = os.path.join(current_app.root_path, "static", "cards")
    os.makedirs(save_dir, exist_ok=True)
    unique = f"{int(time.time())}_{raw}"
    path = os.path.join(save_dir, unique)
    file_storage.save(path)
    return unique


def _remove_card_image_file(filename: Optional[str]) -> None:
    """Удалить файл изображения карточки под static/cards/, если путь безопасен."""
    if not filename or ".." in filename:
        return
    path = os.path.normpath(os.path.join(current_app.root_path, "static", "cards", filename))
    base = os.path.normpath(os.path.join(current_app.root_path, "static", "cards"))
    if not os.path.normcase(path).startswith(os.path.normcase(base + os.sep)):
        return
    if os.path.isfile(path):
        try:
            os.remove(path)
        except OSError:
            pass


def _novel_static_url(subfolder: str, filename: Optional[str]) -> Optional[str]:
    if not filename:
        return None
    return url_for("static", filename=f"novel/{subfolder}/{filename}")
