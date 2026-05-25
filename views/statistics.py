"""Статистика, достижения, рейтинг."""

from flask import render_template, request, redirect, url_for, flash
from flask_login import login_required, current_user

from models import (
    db,
    User,
    School,
    Question,
    QuestionStats,
    Achievement,
    UserAchievement,
)

from views.user_filters import (
    classes_for_student_filters,
    regions_for_student_filters,
    schools_for_student_filters,
)

PER_PAGE_RATING = 30


def register_routes(app) -> None:
    def _coerce_sql_date(value):
        """Привести дату из SQLite к datetime.date (строка/bytes/date)."""
        from datetime import date as _date
        from datetime import datetime as _dt

        if isinstance(value, _date):
            return value
        if isinstance(value, (bytes, bytearray)):
            value = value.decode("utf-8", errors="ignore")
        text = str(value).strip()
        if not text:
            return None
        # Берем только дату до пробела/времени.
        text = text.split(" ", 1)[0]
        try:
            return _dt.strptime(text, "%Y-%m-%d").date()
        except ValueError:
            return None

    def _coerce_sql_text(value):
        """Привести текст из SQLite (str/bytes/None) к обычной строке."""
        if value is None:
            return ""
        if isinstance(value, (bytes, bytearray)):
            return value.decode("utf-8", errors="ignore")
        return str(value)

    @app.route("/statistics")
    @login_required
    def statistics():
        from datetime import date, timedelta
        from sqlalchemy import func

        uid = current_user.id
        period = request.args.get("period", "30", type=str)
        date_from = request.args.get("date_from", type=str)
        date_to = request.args.get("date_to", type=str)

        today = date.today()
        if period == "range" and date_from and date_to:
            try:
                start = _coerce_sql_date(date_from)
                end = _coerce_sql_date(date_to)
                if not start or not end:
                    raise ValueError("invalid date range")
            except (ValueError, TypeError):
                start = today - timedelta(days=30)
                end = today
        else:
            days = 7 if period == "7" else 30
            end = today
            start = today - timedelta(days=days)

        if start > end:
            start, end = end, start

        # Данные по дням: дата -> {questions, achievements, achievement_names}
        days_range = [(start + timedelta(days=i)) for i in range((end - start).days + 1)]
        daily = {d: {"questions": 0, "achievements": 0, "names": []} for d in days_range}

        qs_rows = (
            db.session.query(
                QuestionStats.date,
                func.coalesce(func.sum(Question.points), 0),
            )
            .join(Question, Question.id == QuestionStats.question_id)
            .filter(QuestionStats.user_id == uid, QuestionStats.date >= start, QuestionStats.date <= end)
            .group_by(QuestionStats.date)
        )
        for d, points_sum in qs_rows:
            if d in daily:
                daily[d]["questions"] = int(points_sum or 0)

        from datetime import datetime as dt
        start_dt = dt.combine(start, dt.min.time())
        end_dt = dt.combine(end + timedelta(days=1), dt.min.time())
        ua_rows = (
            db.session.query(
                func.date(UserAchievement.created_at).label("d"),
                func.sum(Achievement.points),
                func.group_concat(Achievement.name),
            )
            .join(Achievement, Achievement.id == UserAchievement.achievement_id)
            .filter(UserAchievement.user_id == uid)
            .filter(UserAchievement.created_at >= start_dt, UserAchievement.created_at < end_dt)
            .group_by(func.date(UserAchievement.created_at))
        )
        for row in ua_rows:
            d = _coerce_sql_date(row.d)
            if not d:
                continue
            if d in daily:
                daily[d]["achievements"] = int(row[1] or 0)
                names_text = _coerce_sql_text(row[2])
                daily[d]["names"] = names_text.split(",") if names_text else []

        chart_data = [
            {
                "date": d.strftime("%d.%m.%Y"),
                "total": daily[d]["questions"] + daily[d]["achievements"],
                "questions": daily[d]["questions"],
                "achievements": daily[d]["achievements"],
                "names": daily[d]["names"],
            }
            for d in days_range
        ]

        return render_template(
            "statistics.html",
            chart_data=chart_data,
            period=period,
            date_from=date_from or start.isoformat(),
            date_to=date_to or end.isoformat(),
        )


    @app.route("/statistics/common")
    @login_required
    def common_statistics():
        """Общая статистика учителя только по своей школе; фильтры: класс и ученик."""
        from collections import OrderedDict
        from datetime import date, timedelta
        from sqlalchemy import func
        if not getattr(current_user, "is_teacher", False):
            flash("Доступ запрещён.", "danger")
            return redirect(url_for("menu"))
        if not getattr(current_user, "school_id", None):
            flash("В профиле учителя не указана школа.", "warning")
            return redirect(url_for("menu"))

        period = request.args.get("period", "30", type=str)
        date_from = request.args.get("date_from", type=str)
        date_to = request.args.get("date_to", type=str)

        class_id = request.args.get("class_id", type=int)
        student_id = request.args.get("student_id", type=int)

        today = date.today()
        if period == "range" and date_from and date_to:
            try:
                start = _coerce_sql_date(date_from)
                end = _coerce_sql_date(date_to)
                if not start or not end:
                    raise ValueError("invalid date range")
            except (ValueError, TypeError):
                start = today - timedelta(days=30)
                end = today
        else:
            days = 7 if period == "7" else 30
            end = today
            start = today - timedelta(days=days)

        if start > end:
            start, end = end, start

        # В статистику попадают только ученики школы текущего учителя.
        group_q = User.query.filter(
            User.is_teacher == False,
            User.is_admin == False,
            User.school_id == current_user.school_id,
        )
        if class_id:
            group_q = group_q.filter(User.class_id == class_id)
        if student_id:
            group_q = group_q.filter(User.id == student_id)

        user_ids = [u.id for u in group_q.all()]

        days_range = [(start + timedelta(days=i)) for i in range((end - start).days + 1)]
        daily = {d: {"questions": 0, "achievements": 0, "names": []} for d in days_range}

        if user_ids:
            qs_rows = (
                db.session.query(
                    QuestionStats.date,
                    func.coalesce(func.sum(Question.points), 0),
                )
                .join(Question, Question.id == QuestionStats.question_id)
                .filter(QuestionStats.user_id.in_(user_ids), QuestionStats.date >= start, QuestionStats.date <= end)
                .group_by(QuestionStats.date)
            )
            for d, points_sum in qs_rows:
                if d in daily:
                    daily[d]["questions"] = int(points_sum or 0)

            from datetime import datetime as dt

            start_dt = dt.combine(start, dt.min.time())
            end_dt = dt.combine(end + timedelta(days=1), dt.min.time())
            ua_rows = (
                db.session.query(
                    func.date(UserAchievement.created_at).label("d"),
                    func.coalesce(func.sum(Achievement.points), 0),
                    func.group_concat(Achievement.name),
                )
                .join(Achievement, Achievement.id == UserAchievement.achievement_id)
                .filter(UserAchievement.user_id.in_(user_ids))
                .filter(UserAchievement.created_at >= start_dt, UserAchievement.created_at < end_dt)
                .group_by(func.date(UserAchievement.created_at))
            )
            for row in ua_rows:
                d = _coerce_sql_date(row.d)
                if not d:
                    continue
                if d in daily:
                    daily[d]["achievements"] = int(row[1] or 0)
                    names_text = _coerce_sql_text(row[2])
                    raw_names = [n.strip() for n in names_text.split(",") if n and n.strip()]
                    counts: OrderedDict[str, int] = OrderedDict()
                    for name in raw_names:
                        counts[name] = counts.get(name, 0) + 1
                    daily[d]["names"] = [
                        f"{name} x{count}" if count > 1 else name
                        for name, count in counts.items()
                    ]

        chart_data = [
            {
                "date": d.strftime("%d.%m.%Y"),
                "total": daily[d]["questions"] + daily[d]["achievements"],
                "questions": daily[d]["questions"],
                "achievements": daily[d]["achievements"],
                "names": daily[d]["names"],
            }
            for d in days_range
        ]

        classes = classes_for_student_filters(school_id=current_user.school_id)
        if class_id and not any(c.id == class_id for c in classes):
            class_id = None
            student_id = None
        students = (
            User.query
            .filter(
                User.is_teacher == False,
                User.is_admin == False,
                User.school_id == current_user.school_id,
                User.class_id == class_id,
            )
            .order_by(User.username)
            .all()
            if class_id
            else []
        )
        students.sort(key=lambda u: ((u.full_name or u.username or "").lower(), (u.username or "").lower()))
        if student_id and not any(s.id == student_id for s in students):
            student_id = None

        return render_template(
            "common_statistics.html",
            chart_data=chart_data,
            period=period,
            date_from=date_from or start.isoformat(),
            date_to=date_to or end.isoformat(),
            classes=classes,
            class_id=class_id,
            students=students,
            student_id=student_id,
        )


    @app.route("/bonuses")
    @login_required
    def bonuses():
        return render_template("bonuses.html")


    @app.route("/achievements")
    @login_required
    def achievements():
        from sqlalchemy import func
        uid = current_user.id
        achievements_list = Achievement.query.order_by(Achievement.id).all()
        rows = []
        total_points_sum = 0
        for ach in achievements_list:
            ua_query = UserAchievement.query.filter_by(user_id=uid, achievement_id=ach.id)
            count = ua_query.count()
            first_row = ua_query.order_by(UserAchievement.created_at.asc()).first()
            first_date = first_row.created_at if first_row else None
            row_points = ach.points * count
            total_points_sum += row_points
            rows.append({
                "achievement": ach,
                "first_date": first_date,
                "count": count,
                "row_points": row_points,
            })
        return render_template(
            "achievements.html",
            rows=rows,
            total_points_sum=total_points_sum,
        )


    @app.route("/rating")
    @login_required
    def rating():
        from sqlalchemy import func

        page = request.args.get("page", 1, type=int)
        if page < 1:
            page = 1
        region_id = request.args.get("region_id", type=int)
        school_id = request.args.get("school_id", type=int)
        class_id = request.args.get("class_id", type=int)
        search = (request.args.get("search") or "").strip()
        if region_id and school_id:
            school = School.query.get(school_id)
            if not school or school.region_id != region_id:
                school_id = None

        # Базовый запрос пользователей с фильтрами
        q = User.query
        if region_id:
            q = q.join(School).filter(School.region_id == region_id)
        if school_id:
            q = q.filter(User.school_id == school_id)
        if class_id:
            q = q.filter(User.class_id == class_id)
        q = q.filter(User.is_teacher == False).filter(User.is_admin == False)
        filtered_users = q.all()

        # Баллы: сумма баллов за правильные ответы (Question.points) + сумма баллов достижений
        achievement_points = (
            db.session.query(UserAchievement.user_id, func.coalesce(func.sum(Achievement.points), 0))
            .join(Achievement, Achievement.id == UserAchievement.achievement_id)
            .group_by(UserAchievement.user_id)
        )
        ach_map = {uid: int(s) for uid, s in achievement_points}

        question_points = (
            db.session.query(
                QuestionStats.user_id,
                func.coalesce(func.sum(Question.points), 0),
            )
            .join(Question, Question.id == QuestionStats.question_id)
            .group_by(QuestionStats.user_id)
        )
        qpoints_map = {uid: int(s) for uid, s in question_points}

        scores = []
        for u in filtered_users:
            total = qpoints_map.get(u.id, 0) + ach_map.get(u.id, 0)
            scores.append((u.id, total))
        scores.sort(key=lambda x: x[1], reverse=True)

        total_count = len(scores)
        total_pages = max(1, (total_count + PER_PAGE_RATING - 1) // PER_PAGE_RATING)
        page = min(page, total_pages)
        start = (page - 1) * PER_PAGE_RATING
        end = start + PER_PAGE_RATING
        page_scores = scores[start:end]

        rows = []
        for i, (uid, balls) in enumerate(page_scores):
            user = User.query.get(uid)
            place = start + i + 1
            region_name = user.school.region.name if user.school and user.school.region else "—"
            school_name = user.school.name if user.school else "—"
            class_name = user.school_class.name if user.school_class else "—"
            rows.append({
                "place": place,
                "user": user,
                "region_name": region_name,
                "school_name": school_name,
                "class_name": class_name,
                "balls": balls,
            })

        # Место в рейтинге для пользователя с указанным Ф.И.О. (поиск не фильтрует таблицу)
        user_place_info = None
        if search:
            for i, (uid, balls) in enumerate(scores):
                user = User.query.get(uid)
                fn = (user.full_name or user.username or "").strip()
                if search.lower() in fn.lower():
                    user_place_info = {"place": i + 1, "name": fn, "balls": balls}
                    break

        regions = regions_for_student_filters()
        schools = schools_for_student_filters(region_id if region_id else None)
        classes = classes_for_student_filters(region_id, school_id)

        return render_template(
            "rating.html",
            rows=rows,
            user_place_info=user_place_info,
            page=page,
            total_pages=total_pages,
            total_count=total_count,
            regions=regions,
            schools=schools,
            classes=classes,
            region_id=region_id,
            school_id=school_id,
            class_id=class_id,
            search=search,
        )
