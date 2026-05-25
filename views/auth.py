"""Авторизация, профиль, меню."""

from flask import render_template, request, redirect, url_for, flash
from flask_login import login_required, login_user, logout_user, current_user

from models import db, User, SchoolClass, School, Region, Question, QuestionStats, Achievement, UserAchievement


def register_routes(app) -> None:
    @app.route("/")
    def index():
        return render_template("index.html")


    @app.route("/register")
    def register():
        """Регистрация отключена — учётные записи создаёт администратор."""
        flash("Регистрация недоступна. Учётные записи создаёт администратор.", "info")
        return redirect(url_for("login"))


    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "POST":
            username = request.form.get("username", "").strip()
            password = request.form.get("password", "")
            user = User.query.filter_by(username=username).first()
            if not user or not user.check_password(password):
                flash("Неверный логин или пароль.", "error")
                return render_template("login.html")

            # Мягкая миграция: после успешного входа переводим legacy scrypt в pbkdf2.
            if user.password_hash.startswith("scrypt:"):
                user.set_password(password)
                db.session.commit()

            login_user(user)
            flash("Вы успешно вошли в систему.", "success")
            next_page = request.args.get("next")
            return redirect(next_page or url_for("menu"))

        return render_template("login.html")


    @app.route("/logout")
    @login_required
    def logout():
        logout_user()
        flash("Вы вышли из системы.", "info")
        return redirect(url_for("index"))


    @app.route("/profile", methods=["GET", "POST"])
    @login_required
    def profile():
        from sqlalchemy import func

        classes = SchoolClass.query.order_by(SchoolClass.name).all()
        schools = School.query.order_by(School.name).all()
        regions = Region.query.order_by(Region.name).all()

        # Редактирование профиля разрешено только администраторам.
        # Ученики и учителя могут только просматривать данные.
        can_edit = bool(getattr(current_user, "is_admin", False))

        if request.method == "POST" and can_edit:
            sid = request.form.get("school_id")
            selected_school = School.query.get(int(sid)) if sid else None
            current_user.school_id = selected_school.id if selected_school else None
            class_id = request.form.get("class_id")
            current_user.class_id = int(class_id) if class_id else None
            curator_region_id = request.form.get("curator_region_id")
            if curator_region_id:
                current_user.curator_region_id = int(curator_region_id)
            else:
                # Если регион не выбран вручную, берём регион школы.
                current_user.curator_region_id = selected_school.region_id if selected_school else None
            db.session.commit()
            flash("Данные сохранены.", "success")
            return redirect(url_for("profile"))

        question_points = (
            db.session.query(func.coalesce(func.sum(Question.points), 0))
            .join(QuestionStats, QuestionStats.question_id == Question.id)
            .filter(QuestionStats.user_id == current_user.id)
            .scalar()
            or 0
        )
        achievement_points = (
            db.session.query(func.coalesce(func.sum(Achievement.points), 0))
            .join(UserAchievement, UserAchievement.achievement_id == Achievement.id)
            .filter(UserAchievement.user_id == current_user.id)
            .scalar()
            or 0
        )
        total_points = int(question_points) + int(achievement_points)

        return render_template(
            "profile.html",
            user=current_user,
            classes=classes,
            schools=schools,
            regions=regions,
            can_edit=can_edit,
            total_points=total_points,
        )

    @app.route("/menu")
    @login_required
    def menu():
        return render_template("menu.html")
