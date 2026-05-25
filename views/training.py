"""Обучение: уроки, новелла."""

import os

from flask import render_template, request, redirect, url_for, flash, send_from_directory, current_app
from flask_login import login_required, current_user

from models import (
    db,
    Topic,
    Lesson,
    LessonScene,
    SceneChoice,
    LessonNovelProgress,
)

from upload_utils import _novel_static_url


def register_routes(app) -> None:
    @app.route("/teacher/training_manage")
    @login_required
    def teacher_training_manage():
        """Раздел учителя: ссылки на управление уроками, тестами, карточками и новеллой."""
        if not getattr(current_user, "is_teacher", False):
            flash("Доступ только для учителей.", "error")
            return redirect(url_for("menu"))
        return render_template("teacher_training_manage.html")


    @app.route("/training")
    @login_required
    def training():
        topics = Topic.query.order_by(Topic.name).all()
        lessons_with_scenes = set(
            row[0] for row in db.session.query(LessonScene.lesson_id).distinct().all()
        )
        novel_by_lesson = {
            p.lesson_id: p
            for p in LessonNovelProgress.query.filter_by(user_id=current_user.id).all()
        }
        for t in topics:
            t.lessons_sorted = sorted(t.lessons, key=lambda l: l.number)
            for lesson in t.lessons_sorted:
                lesson.has_novel = lesson.id in lessons_with_scenes
                lesson.novel_progress = novel_by_lesson.get(lesson.id)
        return render_template("training.html", topics=topics)


    def _novel_first_scene(lesson_id: int):
        return (
            LessonScene.query.filter_by(lesson_id=lesson_id)
            .order_by(LessonScene.order_index, LessonScene.id)
            .first()
        )


    @app.route("/training/novel/<int:lesson_id>", methods=["GET", "POST"])
    @login_required
    def training_novel(lesson_id: int):
        lesson = Lesson.query.get_or_404(lesson_id)
        first = _novel_first_scene(lesson.id)
        if not first:
            flash("Для этого урока ещё не настроена интерактивная новелла.", "error")
            return redirect(url_for("training"))

        progress = LessonNovelProgress.query.filter_by(
            user_id=current_user.id, lesson_id=lesson_id
        ).first()

        if request.method == "POST":
            if request.form.get("action") == "restart":
                if not progress:
                    progress = LessonNovelProgress(
                        user_id=current_user.id,
                        lesson_id=lesson_id,
                        completed=False,
                        current_scene_id=first.id,
                    )
                    db.session.add(progress)
                else:
                    progress.completed = False
                    progress.current_scene_id = first.id
                db.session.commit()
                flash("Прогресс обнулён, начинается новое прохождение.", "info")
                return redirect(url_for("training_novel", lesson_id=lesson_id))

            choice_id = request.form.get("choice_id", type=int)
            if choice_id is None or not progress or progress.completed:
                flash("Некорректное действие.", "error")
                return redirect(url_for("training_novel", lesson_id=lesson_id))

            choice = SceneChoice.query.get(choice_id)
            if not choice or choice.scene_id != progress.current_scene_id:
                flash("Некорректный выбор.", "error")
                return redirect(url_for("training_novel", lesson_id=lesson_id))

            if choice.next_scene_id is None:
                progress.completed = True
            else:
                nxt = LessonScene.query.get(choice.next_scene_id)
                if not nxt or nxt.lesson_id != lesson_id:
                    flash("Ошибка сценария: обратитесь к администратору.", "error")
                    db.session.rollback()
                    return redirect(url_for("training_novel", lesson_id=lesson_id))
                progress.current_scene_id = choice.next_scene_id
                progress.completed = False
            db.session.commit()
            return redirect(url_for("training_novel", lesson_id=lesson_id))

        if not progress:
            progress = LessonNovelProgress(
                user_id=current_user.id,
                lesson_id=lesson_id,
                current_scene_id=first.id,
                completed=False,
            )
            db.session.add(progress)
            db.session.commit()
        elif not progress.completed and progress.current_scene_id is None:
            progress.current_scene_id = first.id
            db.session.commit()

        if progress.completed:
            return render_template(
                "training_novel.html",
                lesson=lesson,
                scene=None,
                progress=progress,
                completed=True,
                bg_url=None,
                sprite_left_url=None,
                sprite_right_url=None,
            )

        scene = LessonScene.query.get(progress.current_scene_id)
        if not scene or scene.lesson_id != lesson.id:
            progress.current_scene_id = first.id
            progress.completed = False
            db.session.commit()
            scene = first

        bg_fn = scene.novel_background.filename if scene.novel_background else None
        bg_url = _novel_static_url("backgrounds", bg_fn)
        sprite_left_url = _novel_static_url(
            "sprites", scene.sprite_left.filename if scene.sprite_left else None
        )
        sprite_right_url = _novel_static_url(
            "sprites", scene.sprite_right.filename if scene.sprite_right else None
        )

        return render_template(
            "training_novel.html",
            lesson=lesson,
            scene=scene,
            progress=progress,
            completed=False,
            bg_url=bg_url,
            sprite_left_url=sprite_left_url,
            sprite_right_url=sprite_right_url,
        )


    @app.route("/lesson/<int:number>")
    @login_required
    def lesson_view(number):
        lesson = Lesson.query.filter_by(number=number).first_or_404()
        lessons_dir = os.path.join(current_app.root_path, "Lessons")
        filename = f"lesson_{number}.html"
        return send_from_directory(lessons_dir, filename)

