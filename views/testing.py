"""Тестирование и результаты попытки."""

import random
import time

from flask import render_template, request, redirect, url_for, flash, session
from flask_login import login_required, current_user

from models import (
    db,
    Topic,
    Test,
    Question,
    Answer,
    QuestionStats,
    TestStats,
    Card,
    UserCard,
    Achievement,
    UserAchievement,
)


def register_routes(app) -> None:
    @app.route("/testing")
    @login_required
    def testing():
        from sqlalchemy import func

        topics = Topic.query.order_by(Topic.name).all()
        total_counts = dict(
            db.session.query(Question.test_id, func.count(Question.id))
            .filter(Question.test_id.isnot(None))
            .group_by(Question.test_id)
            .all()
        )
        answered_counts = dict(
            db.session.query(Question.test_id, func.count(QuestionStats.id))
            .join(QuestionStats, QuestionStats.question_id == Question.id)
            .filter(
                Question.test_id.isnot(None),
                QuestionStats.user_id == current_user.id,
            )
            .group_by(Question.test_id)
            .all()
        )

        return render_template(
            "testing.html",
            topics=topics,
            total_counts=total_counts,
            answered_counts=answered_counts,
        )


    @app.route("/testing/<int:test_id>", methods=["GET", "POST"])
    @login_required
    def testing_quiz(test_id):
        from sqlalchemy import func

        test = Test.query.get_or_404(test_id)
        questions_all = Question.query.filter_by(test_id=test_id).all()

        if not questions_all:
            flash("Для этого урока пока нет вопросов в базе.", "error")
            return redirect(url_for("testing"))

        time_limit_minutes = max(1, int(getattr(test, "duration_minutes", 30) or 30))
        time_limit_seconds = time_limit_minutes * 60

        if request.method == "POST":
            # Время: начало теста в session
            quiz_start = session.pop("quiz_start", None)
            quiz_question_ids = session.pop("quiz_question_ids", None)
            time_minutes = 0.0
            timed_out = False
            if quiz_start is not None:
                elapsed_seconds = max(0, time.time() - quiz_start)
                time_minutes = round(elapsed_seconds / 60, 2)
                timed_out = elapsed_seconds > time_limit_seconds

            # Проверка ответов:
            # вопрос считается правильным, если выбран ТОЧНО тот же набор ответов,
            # который помечен корректным в базе.
            correct = 0
            correct_question_ids = []
            full_question_ids = quiz_question_ids or [q.id for q in questions_all]
            for q_id in full_question_ids:
                selected_answer_ids = set()
                for raw_id in request.form.getlist(f"question_{q_id}"):
                    try:
                        selected_answer_ids.add(int(raw_id))
                    except (ValueError, TypeError):
                        continue

                correct_answer_ids = {
                    a.id for a in Answer.query.filter_by(question_id=q_id, is_correct=True).all()
                }

                if correct_answer_ids and selected_answer_ids == correct_answer_ids:
                    correct += 1
                    correct_question_ids.append(q_id)

            # Сохранение в "Статистика по вопросам" (только новые пары пользователь+вопрос; с датой)
            from datetime import date as date_type
            user_id = current_user.id
            today = date_type.today()
            for q_id in correct_question_ids:
                existing = QuestionStats.query.filter_by(user_id=user_id, question_id=q_id).first()
                if not existing:
                    db.session.add(QuestionStats(user_id=user_id, question_id=q_id, date=today))
            db.session.commit()

            # Учитываем, что часть вопросов могла быть не отвечена:
            # неотвеченные считаются неправильными, поэтому total считаем по всем вопросам попытки.
            total = len(full_question_ids)
            correct = len(correct_question_ids)

            # Сохранение в "Статистика по тестам":
            # лучший результат должен считаться по формуле "получено баллов / максимум баллов"
            total_points_possible = (
                db.session.query(func.coalesce(func.sum(Question.points), 0))
                .filter(Question.id.in_(full_question_ids))
                .scalar()
                if full_question_ids else 0
            )
            earned_points = (
                db.session.query(func.coalesce(func.sum(Question.points), 0))
                .filter(Question.id.in_(correct_question_ids))
                .scalar()
                if correct_question_ids else 0
            )
            result_percent = (earned_points / total_points_possible * 100) if total_points_possible else 0
            db.session.add(TestStats(
                user_id=user_id,
                test_id=test.id,
                result_percent=round(result_percent, 2),
                time_minutes=time_minutes,
            ))
            db.session.commit()

            lesson_for_cards = test.lesson
            new_card = None
            rp = result_percent

            if lesson_for_cards:
                def try_drop(rarity_threshold, rarity_name):
                    if rp < rarity_threshold:
                        return None
                    chance = (rp - rarity_threshold) / 100.0
                    if random.random() >= chance:
                        return None
                    available = Card.query.filter_by(lesson_id=lesson_for_cards.id, rarity=rarity_name).all()
                    if not available:
                        return None
                    owned_ids = {uc.card_id for uc in UserCard.query.filter_by(user_id=user_id).all()}
                    not_owned = [c for c in available if c.id not in owned_ids]
                    if not not_owned:
                        return None
                    chosen = random.choice(not_owned)
                    db.session.add(UserCard(user_id=user_id, card_id=chosen.id))
                    db.session.commit()
                    return chosen

                for threshold, rarity in [(90, "legendary"), (80, "epic"), (70, "rare"), (50, "common")]:
                    new_card = try_drop(threshold, rarity)
                    if new_card is not None:
                        break

            collector_just_earned = None
            if new_card is not None and lesson_for_cards:
                ach_collector = Achievement.query.filter_by(name="Коллекционер").first()
                if ach_collector:
                    total_in_lesson = Card.query.filter_by(lesson_id=lesson_for_cards.id).count()
                    user_card_ids = {uc.card_id for uc in UserCard.query.filter_by(user_id=user_id).all()}
                    lesson_card_ids = {c.id for c in Card.query.filter_by(lesson_id=lesson_for_cards.id).all()}
                    collected = len(lesson_card_ids & user_card_ids)
                    if total_in_lesson > 0 and collected >= total_in_lesson:
                        if not UserAchievement.query.filter_by(user_id=user_id, achievement_id=ach_collector.id, lesson_id=lesson_for_cards.id).first():
                            db.session.add(UserAchievement(user_id=user_id, achievement_id=ach_collector.id, lesson_id=lesson_for_cards.id))
                            db.session.commit()
                            collector_just_earned = f"Коллекционер (Урок {lesson_for_cards.number}: {lesson_for_cards.topic})"

            wrong_question_ids = [qid for qid in full_question_ids if qid not in correct_question_ids]
            wrong_questions = Question.query.filter(Question.id.in_(wrong_question_ids)).all() if wrong_question_ids else []

            ach_sprint = Achievement.query.filter_by(name="Спринтер").first()
            ach_otlichnik = Achievement.query.filter_by(name="Отличник").first()
            ach_neudachnik = Achievement.query.filter_by(name="Неудачник").first()
            new_achievements = []
            if collector_just_earned:
                new_achievements.append(collector_just_earned)
            lesson_for_ach = test.lesson

            if ach_sprint and result_percent >= 90 and time_minutes < 1:
                if not UserAchievement.query.filter_by(user_id=user_id, achievement_id=ach_sprint.id).first():
                    db.session.add(UserAchievement(user_id=user_id, achievement_id=ach_sprint.id, lesson_id=lesson_for_ach.id if lesson_for_ach else None))
                    new_achievements.append(ach_sprint.name)
            if ach_otlichnik and result_percent >= 100 and lesson_for_ach:
                if not UserAchievement.query.filter_by(user_id=user_id, achievement_id=ach_otlichnik.id, lesson_id=lesson_for_ach.id).first():
                    db.session.add(UserAchievement(user_id=user_id, achievement_id=ach_otlichnik.id, lesson_id=lesson_for_ach.id))
                    new_achievements.append(ach_otlichnik.name)
            if ach_neudachnik and result_percent == 0:
                if not UserAchievement.query.filter_by(user_id=user_id, achievement_id=ach_neudachnik.id).first():
                    db.session.add(UserAchievement(user_id=user_id, achievement_id=ach_neudachnik.id, lesson_id=lesson_for_ach.id if lesson_for_ach else None))
                    new_achievements.append(ach_neudachnik.name)
            db.session.commit()

            return render_template(
                "testing_result.html",
                test=test,
                lesson=test.lesson,
                correct=correct,
                total=total,
                earned_points=earned_points,
                total_points=total_points_possible,
                result_percent=round(result_percent, 2),
                time_minutes=time_minutes,
                wrong_questions=wrong_questions,
                new_achievements=new_achievements,
                new_card=new_card,
                timed_out=timed_out,
            )

        session["quiz_start"] = time.time()
        count = min(10, len(questions_all))
        test_q_ids = [q.id for q in questions_all]
        answered_ids = {r.question_id for r in QuestionStats.query.filter(
            QuestionStats.user_id == current_user.id,
            QuestionStats.question_id.in_(test_q_ids),
        ).all()}
        new_q = [q for q in questions_all if q.id not in answered_ids]
        old_q = [q for q in questions_all if q.id in answered_ids]
        chosen = []
        new_pool = list(new_q)
        old_pool = list(old_q)
        random.shuffle(new_pool)
        random.shuffle(old_pool)
        for _ in range(count):
            if random.random() < 0.7 and new_pool:
                chosen.append(new_pool.pop())
            elif old_pool:
                chosen.append(old_pool.pop())
            elif new_pool:
                chosen.append(new_pool.pop())
        if len(chosen) < count:
            remaining = [q for q in questions_all if q not in chosen]
            chosen.extend(random.sample(remaining, min(count - len(chosen), len(remaining))))

        # Сохраняем набор вопросов этой попытки,
        # чтобы на POST было видно и "неотвеченные" (они отсутствуют в form).
        session["quiz_question_ids"] = [q.id for q in chosen]

        quiz_data = []
        for q in chosen:
            answers = list(q.answers)
            random.shuffle(answers)
            quiz_data.append({"question": q, "answers": answers})

        return render_template(
            "testing_quiz.html",
            test=test,
            lesson=test.lesson,
            quiz_data=quiz_data,
            time_limit_minutes=time_limit_minutes,
            time_limit_seconds=time_limit_seconds,
        )

