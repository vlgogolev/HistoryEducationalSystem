"""Логическая навигация «Назад» по иерархии меню приложения (не history браузера)."""

from typing import Dict, List, Optional, Tuple, Union

from flask import request, url_for
from flask_login import current_user

# endpoint -> родительский endpoint; кортеж (endpoint, [ключи из view_args])
ParentRoute = Union[str, Tuple[str, List[str]]]

ENDPOINT_PARENT: Dict[str, Optional[ParentRoute]] = {
    "index": None,
    "login": None,
    "logout": None,
    "menu": None,
    "register": "index",
    "profile": "menu",
    "testing": "menu",
    "training": "menu",
    "results": "menu",
    "statistics": "menu",
    "collection": "menu",
    "achievements": "menu",
    "rating": "menu",
    "bonuses": "menu",
    "common_statistics": "menu",
    "teacher_applications": "menu",
    "teacher_training_manage": "menu",
    "admin_panel": "menu",
    "admin_index": "menu",
    "testing_quiz": "testing",
    "training_novel": "training",
    "lesson_view": "training",
    "results_test_detail": "results",
    "teacher_application": "teacher_applications",
    "admin_panel_applications": "admin_panel",
    "admin_panel_accounts": "admin_panel",
    "admin_panel_curated_regions": "admin_panel",
    "admin_panel_regions": "admin_panel",
    "admin_panel_topics": "admin_panel",
    "admin_panel_lessons": "admin_panel",
    "admin_panel_novel": "admin_panel",
    "admin_panel_tests": "admin_panel",
    "admin_panel_cards": "admin_panel",
    "admin_panel_students": "admin_panel_accounts",
    "admin_panel_lesson_add": "admin_panel_lessons",
    "admin_panel_lesson_edit": "admin_panel_lessons",
    "admin_panel_lesson_novel": "admin_panel_lessons",
    "admin_panel_lesson_novel_scene": ("admin_panel_lesson_novel", ["lesson_id"]),
    "admin_panel_novel_backgrounds": "admin_panel_novel",
    "admin_panel_novel_sprites": "admin_panel_novel",
    "admin_panel_tests_test": "admin_panel_tests",
}


def resolve_back_url() -> Optional[str]:
    endpoint = request.endpoint
    if not endpoint:
        return _default_back_url()

    parent = ENDPOINT_PARENT.get(endpoint)
    if parent is None:
        if endpoint in ENDPOINT_PARENT:
            return None
        return _default_back_url()

    if isinstance(parent, str):
        parent_endpoint = parent
        kwargs = {}
    else:
        parent_endpoint, arg_keys = parent
        view_args = request.view_args or {}
        kwargs = {k: view_args[k] for k in arg_keys if k in view_args}

    return url_for(parent_endpoint, **kwargs)


def _default_back_url() -> Optional[str]:
    if current_user.is_authenticated:
        return url_for("menu")
    return url_for("index")
