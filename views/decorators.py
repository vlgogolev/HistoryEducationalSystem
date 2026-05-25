"""Декораторы доступа для маршрутов."""

from functools import wraps

from flask import redirect, url_for, flash
from flask_login import current_user

def require_admin(f):
    """Декоратор: доступ только для администраторов."""
    from functools import wraps
    @wraps(f)
    def inner(*args, **kwargs):
        if not current_user.is_authenticated:
            return redirect(url_for("login"))
        if not getattr(current_user, "is_admin", False):
            flash("Доступ только для администраторов.", "error")
            return redirect(url_for("menu"))
        return f(*args, **kwargs)
    return inner


def require_teacher_or_admin(f):
    """Доступ для администраторов и учителей (редактирование уроков, тестов, карточек, новеллы)."""
    from functools import wraps

    @wraps(f)
    def inner(*args, **kwargs):
        if not current_user.is_authenticated:
            return redirect(url_for("login"))
        if not (
            getattr(current_user, "is_admin", False) or getattr(current_user, "is_teacher", False)
        ):
            flash("Доступ только для учителей и администраторов.", "error")
            return redirect(url_for("menu"))
        return f(*args, **kwargs)

    return inner


def _require_teacher():
    if not getattr(current_user, "is_teacher", False):
        flash("Доступ только для учителей.", "error")
        return False
    return True


