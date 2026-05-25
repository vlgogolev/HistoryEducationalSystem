"""Вспомогательные функции для заявок и создания учётных записей."""

import secrets
import string
import time
from typing import Optional, Set

from models import User, TeacherApplication, AdminCuratedRegion

def _gen_password(length: int = 10) -> str:
    alphabet = string.ascii_letters + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(length))


def _gen_unique_username(prefix: str = "student") -> str:
    # Генерируем латинский логин без зависимости от ФИО (кириллица/транслит).
    # Уникальность гарантируем проверкой по БД.
    for _ in range(50):
        candidate = f"{prefix}_{secrets.randbelow(10**8):08d}"
        if not User.query.filter_by(username=candidate).first():
            return candidate
    # Фоллбек (практически не должен случаться)
    return f"{prefix}_{int(time.time())}_{secrets.randbelow(10**6)}"


def _is_valid_student_full_name(value: str) -> bool:
    parts = [p for p in (value or "").strip().split() if p]
    return len(parts) >= 3


def _user_region_id_for_applications(user: Optional[User]) -> Optional[int]:
    """Регион пользователя для маршрутизации заявок."""
    if not user:
        return None
    if getattr(user, "curator_region_id", None):
        return int(user.curator_region_id)
    if getattr(user, "school", None) and getattr(user.school, "region_id", None):
        return int(user.school.region_id)
    return None


def _application_teacher_region_id(app_obj: TeacherApplication) -> Optional[int]:
    """Регион учителя по заявке: профильный регион или регион школы заявки."""
    teacher_region = _user_region_id_for_applications(getattr(app_obj, "teacher", None))
    if teacher_region:
        return teacher_region
    if getattr(app_obj, "school", None) and getattr(app_obj.school, "region_id", None):
        return int(app_obj.school.region_id)
    return None


def _admin_curated_region_ids(user_id: int) -> Set[int]:
    """ID регионов (Region), которые администратор курирует."""
    return {
        row.region_id
        for row in AdminCuratedRegion.query.filter_by(user_id=user_id).all()
    }


