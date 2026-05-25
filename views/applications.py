"""Заявки учителей и обработка администратором; курируемые регионы."""

from datetime import datetime

from flask import render_template, request, redirect, url_for, flash
from flask_login import login_required, current_user

from models import (
    db,
    User,
    SchoolClass,
    School,
    Region,
    TeacherApplication,
    TeacherApplicationItem,
    AdminCuratedRegion,
)

from views.decorators import require_admin, _require_teacher
from views.application_helpers import (
    _gen_password,
    _gen_unique_username,
    _is_valid_student_full_name,
    _application_teacher_region_id,
    _admin_curated_region_ids,
)


def register_routes(app) -> None:
    @app.route("/admin_panel/curated_regions", methods=["GET", "POST"])
    @login_required
    @require_admin
    def admin_panel_curated_regions():
        """Список регионов, которые курирует текущий администратор: добавление и удаление."""
        if request.method == "POST":
            action = request.form.get("action")
            if action == "add":
                rid = request.form.get("region_id", type=int)
                if not rid or not Region.query.get(rid):
                    flash("Выберите регион из списка.", "error")
                elif AdminCuratedRegion.query.filter_by(user_id=current_user.id, region_id=rid).first():
                    flash("Этот регион уже в списке.", "info")
                else:
                    db.session.add(AdminCuratedRegion(user_id=current_user.id, region_id=rid))
                    db.session.commit()
                    flash("Регион добавлен.", "success")
                return redirect(url_for("admin_panel_curated_regions"))
            if action == "remove":
                rid = request.form.get("region_id", type=int)
                row = (
                    AdminCuratedRegion.query.filter_by(user_id=current_user.id, region_id=rid).first()
                    if rid
                    else None
                )
                if row:
                    db.session.delete(row)
                    db.session.commit()
                    flash("Регион удалён из списка курирования.", "success")
                return redirect(url_for("admin_panel_curated_regions"))
            return redirect(url_for("admin_panel_curated_regions"))

        curated_rows = (
            AdminCuratedRegion.query.filter_by(user_id=current_user.id)
            .join(Region, AdminCuratedRegion.region_id == Region.id)
            .order_by(Region.name)
            .all()
        )
        curated_ids = {r.region_id for r in curated_rows}
        all_regions = Region.query.order_by(Region.name).all()
        available_regions = [r for r in all_regions if r.id not in curated_ids]
        return render_template(
            "admin_panel_curated_regions.html",
            curated_rows=curated_rows,
            available_regions=available_regions,
        )


    @app.route("/teacher_application", methods=["GET", "POST"])
    @login_required
    def teacher_application():
        # Совместимость со старой ссылкой: страница заявок теперь единая.
        return redirect(url_for("teacher_applications"))


    @app.route("/teacher_applications", methods=["GET", "POST"])
    @login_required
    def teacher_applications():
        from sqlalchemy.orm import joinedload

        if not _require_teacher():
            return redirect(url_for("menu"))
        if current_user.school_id is None:
            flash("В профиле не указана школа. Укажите школу в профиле для отправки заявки.", "error")
            return redirect(url_for("profile"))

        school = School.query.get(current_user.school_id)
        classes = SchoolClass.query.order_by(SchoolClass.name).all()

        if request.method == "POST":
            action = request.form.get("action")
            if action == "submit":
                class_id = request.form.get("class_id", type=int)
                sc = SchoolClass.query.get(class_id) if class_id else None
                if not sc:
                    flash("Выберите класс из списка.", "error")
                    return redirect(url_for("teacher_applications"))

                names = request.form.getlist("student_full_name[]")
                cleaned = []
                for n in names:
                    n = (n or "").strip()
                    if n:
                        cleaned.append(n)

                if not cleaned:
                    flash("Добавьте хотя бы одного ученика (Ф.И.О.).", "error")
                    return redirect(url_for("teacher_applications"))
                invalid = [n for n in cleaned if not _is_valid_student_full_name(n)]
                if invalid:
                    flash("Ф.И.О. каждого ученика должно содержать минимум три слова (например: Фамилия Имя Отчество).", "error")
                    return redirect(url_for("teacher_applications"))

                app_row = TeacherApplication(
                    teacher_id=current_user.id,
                    school_id=current_user.school_id,
                )
                db.session.add(app_row)
                db.session.flush()
                for full_name in cleaned:
                    db.session.add(
                        TeacherApplicationItem(
                            application_id=app_row.id,
                            student_full_name=full_name,
                            class_name=sc.name,
                        )
                    )
                db.session.commit()
                flash("Заявка отправлена администратору.", "success")
                return redirect(url_for("teacher_applications"))
            if action == "resubmit":
                application_id = request.form.get("application_id", type=int)
                app_row = (
                    TeacherApplication.query.options(joinedload(TeacherApplication.items))
                    .filter(TeacherApplication.id == application_id, TeacherApplication.teacher_id == current_user.id)
                    .first()
                    if application_id
                    else None
                )
                if not app_row:
                    flash("Заявка не найдена.", "error")
                    return redirect(url_for("teacher_applications"))
                if not app_row.returned_at:
                    flash("Эту заявку нельзя редактировать повторно.", "error")
                    return redirect(url_for("teacher_applications", application_id=app_row.id))

                class_id = request.form.get("class_id", type=int)
                sc = SchoolClass.query.get(class_id) if class_id else None
                if not sc:
                    flash("Выберите класс из списка.", "error")
                    return redirect(url_for("teacher_applications", application_id=app_row.id))

                names = request.form.getlist("student_full_name[]")
                cleaned = []
                for n in names:
                    n = (n or "").strip()
                    if n:
                        cleaned.append(n)
                if not cleaned:
                    flash("Добавьте хотя бы одного ученика (Ф.И.О.).", "error")
                    return redirect(url_for("teacher_applications", application_id=app_row.id))
                invalid = [n for n in cleaned if not _is_valid_student_full_name(n)]
                if invalid:
                    flash("Ф.И.О. каждого ученика должно содержать минимум три слова (например: Фамилия Имя Отчество).", "error")
                    return redirect(url_for("teacher_applications", application_id=app_row.id))

                TeacherApplicationItem.query.filter_by(application_id=app_row.id).delete()
                for full_name in cleaned:
                    db.session.add(
                        TeacherApplicationItem(
                            application_id=app_row.id,
                            student_full_name=full_name,
                            class_name=sc.name,
                        )
                    )

                app_row.processed_at = None
                app_row.sent_to_teacher_at = None
                app_row.returned_at = None
                app_row.return_comment = None
                db.session.commit()
                flash("Заявка исправлена и повторно отправлена администратору.", "success")
                return redirect(url_for("teacher_applications", application_id=app_row.id))

        application_id = request.args.get("application_id", type=int)
        applications = (
            TeacherApplication.query.options(
                joinedload(TeacherApplication.school),
                joinedload(TeacherApplication.items),
            )
            .filter(TeacherApplication.teacher_id == current_user.id)
            .order_by(TeacherApplication.created_at.desc(), TeacherApplication.id.desc())
            .all()
        )
        current = None
        if application_id:
            current = next((a for a in applications if a.id == application_id), None)
            if current is None:
                current = (
                    TeacherApplication.query.options(
                        joinedload(TeacherApplication.school),
                        joinedload(TeacherApplication.items),
                    )
                    .filter(TeacherApplication.teacher_id == current_user.id, TeacherApplication.id == application_id)
                    .first()
                )
        return render_template(
            "teacher_applications.html",
            applications=applications,
            current=current,
            school=school,
            classes=classes,
        )


    @app.route("/admin_panel/applications", methods=["GET", "POST"])
    @login_required
    @require_admin
    def admin_panel_applications():
        from sqlalchemy.orm import joinedload

        curated_ids = _admin_curated_region_ids(current_user.id)

        application_id = request.args.get("application_id", type=int)
        if request.method == "POST":
            action = request.form.get("action")
            application_id = request.form.get("application_id", type=int) or application_id
            if action == "process" and application_id:
                current = (
                    TeacherApplication.query.options(
                        joinedload(TeacherApplication.teacher),
                        joinedload(TeacherApplication.school),
                        joinedload(TeacherApplication.items),
                    )
                    .get(application_id)
                )
                if not current:
                    flash("Заявка не найдена.", "error")
                    return redirect(url_for("admin_panel_applications"))
                app_region = _application_teacher_region_id(current)
                if not app_region or app_region not in curated_ids:
                    flash("Доступ запрещён: заявка не входит в ваши курируемые регионы.", "error")
                    return redirect(url_for("admin_panel_applications"))
                if current.processed_at:
                    flash("Заявка уже обработана.", "info")
                    return redirect(url_for("admin_panel_applications", application_id=current.id))
                if current.returned_at:
                    flash("Сначала дождитесь исправления заявки учителем.", "error")
                    return redirect(url_for("admin_panel_applications", application_id=current.id))

                # Создаём учётные записи по строкам заявки.
                for it in current.items:
                    if it.created_user_id:
                        continue
                    class_name = (it.class_name or "").strip()
                    if not class_name:
                        continue
                    sc = SchoolClass.query.filter_by(name=class_name).first()
                    if not sc:
                        sc = SchoolClass(name=class_name)
                        db.session.add(sc)
                        db.session.flush()

                    username = _gen_unique_username("student")
                    password = _gen_password(10)
                    u = User(
                        username=username,
                        full_name=it.student_full_name,
                        school_id=current.school_id,
                        class_id=sc.id,
                        is_teacher=False,
                        is_admin=False,
                    )
                    u.set_password(password)
                    db.session.add(u)
                    db.session.flush()

                    it.created_user_id = u.id
                    it.generated_username = username
                    it.generated_password = password

                current.processed_at = datetime.utcnow()
                db.session.commit()
                flash("Учётные записи созданы. Логины и пароли показаны в таблице.", "success")
                return redirect(url_for("admin_panel_applications", application_id=current.id))
            if action == "return_to_teacher" and application_id:
                current = (
                    TeacherApplication.query.options(
                        joinedload(TeacherApplication.teacher),
                        joinedload(TeacherApplication.school),
                        joinedload(TeacherApplication.items),
                    )
                    .get(application_id)
                )
                if not current:
                    flash("Заявка не найдена.", "error")
                    return redirect(url_for("admin_panel_applications"))
                app_region = _application_teacher_region_id(current)
                if not app_region or app_region not in curated_ids:
                    flash("Доступ запрещён: заявка не входит в ваши курируемые регионы.", "error")
                    return redirect(url_for("admin_panel_applications"))
                if current.processed_at:
                    flash("Нельзя вернуть уже обработанную заявку.", "error")
                    return redirect(url_for("admin_panel_applications", application_id=current.id))

                comment = (request.form.get("return_comment") or "").strip()
                if not comment:
                    flash("Укажите комментарий для учителя.", "error")
                    return redirect(url_for("admin_panel_applications", application_id=current.id))

                current.returned_at = datetime.utcnow()
                current.return_comment = comment
                current.sent_to_teacher_at = None
                db.session.commit()
                flash("Заявка возвращена учителю на исправление.", "success")
                return redirect(url_for("admin_panel_applications", application_id=current.id))
            if action == "send_to_teacher" and application_id:
                current = (
                    TeacherApplication.query.options(
                        joinedload(TeacherApplication.teacher),
                        joinedload(TeacherApplication.school),
                        joinedload(TeacherApplication.items),
                    )
                    .get(application_id)
                )
                if not current:
                    flash("Заявка не найдена.", "error")
                    return redirect(url_for("admin_panel_applications"))
                app_region = _application_teacher_region_id(current)
                if not app_region or app_region not in curated_ids:
                    flash("Доступ запрещён: заявка не входит в ваши курируемые регионы.", "error")
                    return redirect(url_for("admin_panel_applications"))
                if not current.processed_at:
                    flash("Сначала обработайте заявку (создайте учётные записи).", "error")
                    return redirect(url_for("admin_panel_applications", application_id=current.id))
                if current.sent_to_teacher_at:
                    flash("Результат уже отправлен учителю.", "info")
                    return redirect(url_for("admin_panel_applications", application_id=current.id))
                current.sent_to_teacher_at = datetime.utcnow()
                db.session.commit()
                flash("Список логинов и паролей отправлен учителю.", "success")
                return redirect(url_for("admin_panel_applications", application_id=current.id))

        raw_apps = (
            TeacherApplication.query.options(
                joinedload(TeacherApplication.teacher),
                joinedload(TeacherApplication.school),
                joinedload(TeacherApplication.items),
            )
            .order_by(TeacherApplication.created_at.desc(), TeacherApplication.id.desc())
            .all()
        )
        applications = []
        for a in raw_apps:
            rid = _application_teacher_region_id(a)
            if rid and rid in curated_ids:
                applications.append(a)
        current = None
        if application_id:
            current = next((a for a in applications if a.id == application_id), None)
            if not current:
                flash("Заявка не найдена или недоступна в ваших курируемых регионах.", "error")
        return render_template(
            "admin_panel_applications.html",
            applications=applications,
            current=current,
            has_curated_regions=bool(curated_ids),
        )
