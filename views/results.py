"""Результаты, коллекция, детализация теста."""

from flask import render_template, request, redirect, url_for, flash
from flask_login import login_required, current_user

from models import (
    db,
    User,
    Test,
    TestStats,
    Question,
    QuestionStats,
    Card,
    UserCard,
    Lesson,
    Topic,
)

from views.user_filters import classes_for_student_filters


def register_routes(app) -> None:
    def _results_student():
        """Результаты для ученика — по пройденным тестам текущего пользователя."""
        from sqlalchemy import func
        uid = current_user.id
        tests_list = Test.query.order_by(Test.topic_id, Test.id).all()
        rows = []
        total_time_sum = 0.0
        total_points = 0
        total_questions_all = 0

        for test in tests_list:
            best_row = (
                TestStats.query.filter_by(test_id=test.id, user_id=uid)
                .order_by(TestStats.result_percent.desc())
                .first()
            )
            best_result = round(best_row.result_percent, 2) if best_row else None
            best_time = round(best_row.time_minutes, 2) if best_row else None

            time_agg = (
                db.session.query(func.coalesce(func.sum(TestStats.time_minutes), 0))
                .filter(TestStats.test_id == test.id, TestStats.user_id == uid)
                .scalar()
            )
            test_total_time = round(float(time_agg), 2)
            total_time_sum += test_total_time

            question_ids = [q.id for q in test.questions]
            points = (
                db.session.query(func.coalesce(func.sum(Question.points), 0))
                .join(QuestionStats, QuestionStats.question_id == Question.id)
                .filter(
                    QuestionStats.user_id == uid,
                    Question.id.in_(question_ids),
                )
                .scalar()
                if question_ids else 0
            )
            max_points = (
                db.session.query(func.coalesce(func.sum(Question.points), 0))
                .filter(Question.id.in_(question_ids))
                .scalar()
                if question_ids else 0
            )
            total_points += points
            total_questions_all += max_points

            rows.append(
                {
                    "test": test,
                    "topic_id": test.topic_id,
                    "topic_name": test.topic.name if test.topic else "Без темы",
                    "lesson": test.lesson,
                    "best_result": best_result,
                    "best_time": best_time,
                    "total_time": test_total_time,
                    "points": points,
                    "max_points": max_points,
                }
            )

        topic_groups_map = {}
        for r in rows:
            tid = r["topic_id"] or 0
            if tid not in topic_groups_map:
                topic_groups_map[tid] = {
                    "topic_name": r["topic_name"],
                    "rows": [],
                    "topic_points": 0,
                    "topic_max_points": 0,
                }
            topic_groups_map[tid]["rows"].append(r)
            topic_groups_map[tid]["topic_points"] += int(r["points"] or 0)
            topic_groups_map[tid]["topic_max_points"] += int(r["max_points"] or 0)
        topic_groups = list(topic_groups_map.values())
        topic_groups.sort(key=lambda g: g["topic_name"])

        return render_template(
            "results.html",
            teacher_view=False,
            topic_groups=topic_groups,
            total_time_sum=round(total_time_sum, 2),
            total_points=total_points,
            total_questions_all=total_questions_all,
            classes=[],
            class_id=None,
        )


    def _results_teacher(class_id, student_id):
        """Результаты для учителя — сводная таблица по урокам или результаты выбранного ученика."""
        from sqlalchemy import func
        school_id = current_user.school_id
        if not school_id:
            flash("Укажите школу в профиле для просмотра результатов.", "warning")
            return redirect(url_for("profile"))

        student_q = User.query.filter(User.school_id == school_id, User.is_teacher == False)
        if class_id:
            student_q = student_q.filter(User.class_id == class_id)
        students = student_q.order_by(User.username).all()
        students.sort(key=lambda u: ((u.full_name or u.username or "").lower(), (u.username or "").lower()))
        student_ids = [u.id for u in students]

        classes = classes_for_student_filters(school_id=school_id)
        tests_list = Test.query.order_by(Test.topic_id, Test.id).all()

        if student_id:
            if student_id not in student_ids:
                student_id = None
            if student_id:
                uid = student_id
                rows = []
                total_time_sum = 0.0
                total_points = 0
                total_questions_all = 0
                for test in tests_list:
                    best_row = (
                        TestStats.query.filter_by(test_id=test.id, user_id=uid)
                        .order_by(TestStats.result_percent.desc())
                        .first()
                    )
                    best_result = round(best_row.result_percent, 2) if best_row else None
                    best_time = round(best_row.time_minutes, 2) if best_row else None
                    time_agg = (
                        db.session.query(func.coalesce(func.sum(TestStats.time_minutes), 0))
                        .filter(TestStats.test_id == test.id, TestStats.user_id == uid)
                        .scalar()
                    )
                    test_total_time = round(float(time_agg), 2)
                    total_time_sum += test_total_time
                    question_ids = [q.id for q in test.questions]
                    points = (
                        db.session.query(func.coalesce(func.sum(Question.points), 0))
                        .join(QuestionStats, QuestionStats.question_id == Question.id)
                        .filter(
                            QuestionStats.user_id == uid,
                            Question.id.in_(question_ids),
                        )
                        .scalar()
                        if question_ids else 0
                    )
                    max_points = (
                        db.session.query(func.coalesce(func.sum(Question.points), 0))
                        .filter(Question.id.in_(question_ids))
                        .scalar()
                        if question_ids else 0
                    )
                    total_points += points
                    total_questions_all += max_points
                    rows.append({
                        "test": test,
                        "topic_id": test.topic_id,
                        "topic_name": test.topic.name if test.topic else "Без темы",
                        "lesson": test.lesson,
                        "best_result": best_result,
                        "best_time": best_time,
                        "total_time": test_total_time,
                        "points": points,
                        "max_points": max_points,
                    })
                topic_groups_map = {}
                for r in rows:
                    tid = r["topic_id"] or 0
                    if tid not in topic_groups_map:
                        topic_groups_map[tid] = {
                            "topic_name": r["topic_name"],
                            "rows": [],
                            "topic_points": 0,
                            "topic_max_points": 0,
                        }
                    topic_groups_map[tid]["rows"].append(r)
                    topic_groups_map[tid]["topic_points"] += int(r["points"] or 0)
                    topic_groups_map[tid]["topic_max_points"] += int(r["max_points"] or 0)
                topic_groups = list(topic_groups_map.values())
                topic_groups.sort(key=lambda g: g["topic_name"])
                selected_student = User.query.get(uid)
                return render_template(
                    "results.html",
                    teacher_view=True,
                    teacher_student_filter=True,
                    topic_groups=topic_groups,
                    classes=classes,
                    class_id=class_id,
                    students=students,
                    student_id=student_id,
                    selected_student=selected_student,
                    total_time_sum=round(total_time_sum, 2),
                    total_points=total_points,
                    total_questions_all=total_questions_all,
                )

        # Сводная таблица по тестам
        rows = []
        for test in tests_list:
            if not student_ids:
                students_count = 0
                avg_result = None
            else:
                subq = (
                    db.session.query(
                        TestStats.user_id,
                        func.max(TestStats.result_percent).label("max_res"),
                    )
                    .filter(
                        TestStats.test_id == test.id,
                        TestStats.user_id.in_(student_ids),
                    )
                    .group_by(TestStats.user_id)
                )
                subq = subq.subquery()
                cnt = db.session.query(func.count(subq.c.user_id)).scalar() or 0
                total_sum = db.session.query(func.coalesce(func.sum(subq.c.max_res), 0)).scalar() or 0
                students_count = cnt
                avg_result = round(total_sum / cnt, 2) if cnt else None

            rows.append(
                {
                    "test": test,
                    "topic_id": test.topic_id,
                    "topic_name": test.topic.name if test.topic else "Без темы",
                    "lesson": test.lesson,
                    "students_count": students_count,
                    "avg_result": avg_result,
                }
            )

        topic_groups_map = {}
        for r in rows:
            tid = r["topic_id"] or 0
            if tid not in topic_groups_map:
                topic_groups_map[tid] = {"topic_name": r["topic_name"], "rows": []}
            topic_groups_map[tid]["rows"].append(r)
        topic_groups = list(topic_groups_map.values())
        topic_groups.sort(key=lambda g: g["topic_name"])

        return render_template(
            "results.html",
            teacher_view=True,
            teacher_student_filter=False,
            topic_groups=topic_groups,
            classes=classes,
            class_id=class_id,
            students=students,
            student_id=None,
            selected_student=None,
            total_time_sum=None,
            total_points=None,
            total_questions_all=None,
        )


    @app.route("/results")
    @login_required
    def results():
        class_id = request.args.get("class_id", type=int)
        student_id = request.args.get("student_id", type=int)
        if current_user.is_teacher:
            return _results_teacher(class_id, student_id)
        return _results_student()


    @app.route("/collection")
    @login_required
    def collection():
        user_id = current_user.id
        user_cards = (
            db.session.query(UserCard)
            .join(Card, UserCard.card_id == Card.id)
            .filter(UserCard.user_id == user_id)
            .all()
        )
        cards_by_lesson = {}
        for uc in user_cards:
            c = uc.card
            lid = c.lesson_id
            if lid not in cards_by_lesson:
                cards_by_lesson[lid] = []
            cards_by_lesson[lid].append(c)

        # Уроки, у которых есть хотя бы одна карточка в базе
        lesson_ids_with_cards = db.session.query(Card.lesson_id).distinct().all()
        lesson_ids_with_cards = [x[0] for x in lesson_ids_with_cards]
        lessons = Lesson.query.filter(Lesson.id.in_(lesson_ids_with_cards)).order_by(Lesson.number).all()

        lesson_groups = []
        for lesson in lessons:
            total = Card.query.filter_by(lesson_id=lesson.id).count()
            user_cards_list = cards_by_lesson.get(lesson.id, [])
            lesson_groups.append({
                "lesson": lesson,
                "total": total,
                "cards": sorted(user_cards_list, key=lambda c: (["legendary", "epic", "rare", "common"].index(c.rarity) if c.rarity in ["legendary", "epic", "rare", "common"] else 4, c.title)),
            })

        groups_by_lesson_id = {g["lesson"].id: g for g in lesson_groups}
        topic_groups = []
        for topic in Topic.query.order_by(Topic.name).all():
            section = []
            for lesson in sorted(topic.lessons, key=lambda l: l.number):
                if lesson.id in groups_by_lesson_id:
                    section.append(groups_by_lesson_id[lesson.id])
            if section:
                topic_groups.append({"topic": topic, "lesson_groups": section})

        orphan_groups = [
            g for g in lesson_groups if g["lesson"].topic_id is None
        ]
        if orphan_groups:
            topic_groups.append({
                "topic": None,
                "topic_name": "Без темы",
                "lesson_groups": sorted(orphan_groups, key=lambda g: g["lesson"].number),
            })

        return render_template("collection.html", topic_groups=topic_groups)


    @app.route("/results/test/<int:test_id>")
    @login_required
    def results_test_detail(test_id):
        """Для учителя: список учеников, проходивших тест, с результатами."""
        from sqlalchemy import func
        if not current_user.is_teacher or not current_user.school_id:
            flash("Доступ запрещён.", "danger")
            return redirect(url_for("menu"))

        test = Test.query.get_or_404(test_id)
        class_id = request.args.get("class_id", type=int)

        student_q = User.query.filter(
            User.school_id == current_user.school_id, User.is_teacher == False
        )
        if class_id:
            student_q = student_q.filter(User.class_id == class_id)
        student_ids = [u.id for u in student_q.all()]

        rows = []
        if student_ids:
            for uid in student_ids:
                user = User.query.get(uid)
                attempts = TestStats.query.filter_by(test_id=test.id, user_id=uid).count()
                best_row = (
                    TestStats.query.filter_by(test_id=test.id, user_id=uid)
                    .order_by(TestStats.result_percent.desc())
                    .first()
                )
                best_result = round(best_row.result_percent, 2) if best_row else None
                best_time = round(best_row.time_minutes, 2) if best_row else None
                time_agg = (
                    db.session.query(func.coalesce(func.sum(TestStats.time_minutes), 0))
                    .filter(TestStats.test_id == test.id, TestStats.user_id == uid)
                    .scalar()
                )
                total_time = round(float(time_agg), 2)
                question_ids = [q.id for q in test.questions]
                points = (
                    db.session.query(func.coalesce(func.sum(Question.points), 0))
                    .join(QuestionStats, QuestionStats.question_id == Question.id)
                    .filter(
                        QuestionStats.user_id == uid,
                        Question.id.in_(question_ids),
                    )
                    .scalar()
                    if question_ids else 0
                )
                max_points = (
                    db.session.query(func.coalesce(func.sum(Question.points), 0))
                    .filter(Question.id.in_(question_ids))
                    .scalar()
                    if question_ids else 0
                )
                rows.append({
                    "user": user,
                    "attempts": attempts,
                    "best_result": best_result,
                    "best_time": best_time,
                    "total_time": total_time,
                    "points": points,
                    "max_points": max_points,
                })
            rows = [r for r in rows if r["attempts"] > 0]
            rows.sort(
                key=lambda r: (
                    -int(r["points"] or 0),
                    ((r["user"].full_name or r["user"].username or "")).lower(),
                ),
            )

        classes = classes_for_student_filters(school_id=current_user.school_id)
        return render_template(
            "results_test_detail.html",
            test=test,
            lesson=test.lesson,
            rows=rows,
            classes=classes,
            class_id=class_id,
        )

