"""Точка входа Flask-приложения: конфигурация и подключение модулей маршрутов."""

import os
from flask import Flask
from typing import Optional

from db_init import init_db
from extensions import login_manager
from models import User, db
from views import register_views
from views.navigation import resolve_back_url

app = Flask(__name__)

app.config["SECRET_KEY"] = "change-me-in-production"
# Явно указываем путь к instance/users.db, чтобы исключить чтение "не той" БД
# из другого рабочего каталога процесса на хостинге.
db_file = os.path.join(app.root_path, "instance", "users.db")
app.config["SQLALCHEMY_DATABASE_URI"] = f"sqlite:///{db_file}"
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["FULL_NAME_ENCRYPTION_FALLBACK_KEYS"] = os.getenv(
    "FULL_NAME_ENCRYPTION_FALLBACK_KEYS",
    "change-me-in-production::full_name_v1",
)

db.init_app(app)
login_manager.init_app(app)


@login_manager.user_loader
def load_user(user_id: str) -> Optional[User]:
    """Загрузка пользователя по ID (Flask-Login)."""
    return User.query.get(int(user_id))


register_views(app)


@app.context_processor
def inject_back_url():
    return {"back_url": resolve_back_url()}


# В CGI/WSGI-режиме __main__ не вызывается, поэтому инициализируем БД при импорте.
init_db(app)


if __name__ == "__main__":
    app.run(debug=True)
