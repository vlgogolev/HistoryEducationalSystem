"""Шифрование/дешифрование Ф.И.О. для хранения в БД."""

import base64
import hashlib
import os
from functools import lru_cache
from typing import List, Optional, Set

from cryptography.fernet import Fernet, InvalidToken
from flask import current_app, has_app_context

_ENC_PREFIX = "enc::"
_ENV_KEY = "FULL_NAME_ENCRYPTION_KEY"
_CFG_KEY = "FULL_NAME_ENCRYPTION_KEY"


def _secret_material() -> str:
    """Материал ключа для Fernet: env -> config -> SECRET_KEY."""
    env_value = os.getenv(_ENV_KEY)
    if env_value:
        return env_value
    if has_app_context():
        cfg_value = current_app.config.get(_CFG_KEY)
        if cfg_value:
            return str(cfg_value)
        return f"{current_app.config.get('SECRET_KEY', '')}::full_name_v1"
    return "change-me-in-production::full_name_v1"


def _candidate_materials() -> List[str]:
    """Список материалов ключа для попыток дешифровки (текущий + fallback)."""
    candidates: List[str] = []

    env_value = os.getenv(_ENV_KEY)
    if env_value:
        candidates.append(env_value)

    if has_app_context():
        cfg_value = current_app.config.get(_CFG_KEY)
        if cfg_value:
            candidates.append(str(cfg_value))

        secret_key = str(current_app.config.get("SECRET_KEY", "") or "")
        if secret_key:
            candidates.append(f"{secret_key}::full_name_v1")

        # Поддержка legacy: список материалов ключа через запятую.
        # Пример: FULL_NAME_ENCRYPTION_FALLBACK_KEYS="old1,old2"
        fallback_raw = current_app.config.get("FULL_NAME_ENCRYPTION_FALLBACK_KEYS")
        if fallback_raw:
            for part in str(fallback_raw).split(","):
                key_material = part.strip()
                if key_material:
                    candidates.append(key_material)
    else:
        candidates.append("change-me-in-production::full_name_v1")

    # Глобальный legacy-material для совместимости со старыми БД.
    candidates.append("change-me-in-production::full_name_v1")

    unique: List[str] = []
    seen: Set[str] = set()
    for material in candidates:
        if material and material not in seen:
            seen.add(material)
            unique.append(material)
    return unique


def _build_fernet_key(material: str) -> bytes:
    digest = hashlib.sha256(material.encode("utf-8")).digest()
    return base64.urlsafe_b64encode(digest)


@lru_cache(maxsize=8)
def _fernet_from_material(material: str) -> Fernet:
    return Fernet(_build_fernet_key(material))


def _fernet() -> Fernet:
    return _fernet_from_material(_secret_material())


def is_encrypted_value(value: Optional[str]) -> bool:
    return bool(value and value.startswith(_ENC_PREFIX))


def encrypt_value(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    text = value.strip()
    if not text:
        return None
    if is_encrypted_value(text):
        return text
    token = _fernet().encrypt(text.encode("utf-8")).decode("ascii")
    return f"{_ENC_PREFIX}{token}"


def decrypt_value(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    text = value.strip()
    if not text:
        return None
    if not is_encrypted_value(text):
        # Совместимость со старыми данными (до миграции).
        return text
    token = text[len(_ENC_PREFIX):]
    for material in _candidate_materials():
        try:
            plain = _fernet_from_material(material).decrypt(token.encode("ascii"))
            return plain.decode("utf-8")
        except (InvalidToken, UnicodeDecodeError):
            continue

    # Не ломаем интерфейс при старых/повреждённых данных.
    return text


def is_encrypted_full_name(value: Optional[str]) -> bool:
    return is_encrypted_value(value)


def encrypt_full_name(value: Optional[str]) -> Optional[str]:
    return encrypt_value(value)


def decrypt_full_name(value: Optional[str]) -> Optional[str]:
    return decrypt_value(value)

