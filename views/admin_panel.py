"""Панель администратора и учителя: контент, тесты, аккаунты."""

import json
import os

from flask import render_template, request, redirect, url_for, flash, abort, current_app
from flask_login import login_required, current_user

from models import (
    db,
    User,
    SchoolClass,
    School,
    Region,
    Topic,
    Lesson,
    Test,
    Question,
    Answer,
    Card,
    UserCard,
    LessonScene,
    SceneChoice,
    NovelBackground,
    NovelSprite,
)

from upload_utils import _novel_save_upload, _card_save_upload, _remove_card_image_file
from views.decorators import require_admin, require_teacher_or_admin
from views.user_filters import classes_for_student_filters


def register_routes(app) -> None:
    @app.route("/admin_panel")
    @login_required
    @require_admin
    def admin_panel():
        """Главная панель администратора."""
        return render_template("admin_panel.html")


    @app.route("/admin_panel/regions", methods=["GET", "POST"])
    @login_required
    @require_admin
    def admin_panel_regions():
        """Управление регионами (Region) и школами."""
        if request.method == "POST":
            action = request.form.get("action")
            if action == "add_region":
                name = (request.form.get("region_name") or "").strip()
                if not name:
                    flash("Введите название региона.", "error")
                else:
                    db.session.add(Region(name=name))
                    db.session.commit()
                    flash("Регион добавлен.", "success")
                return redirect(url_for("admin_panel_regions"))
            if action == "add_school":
                region_id = request.form.get("region_id", type=int)
                name = (request.form.get("school_name") or "").strip()
                address = (request.form.get("school_address") or "").strip()
                if not region_id or not name:
                    flash("Выберите регион и укажите название школы.", "error")
                    return redirect(url_for("admin_panel_regions"))
                school = School(name=name, region_id=region_id, address=address or None)
                db.session.add(school)
                db.session.commit()
                flash("Школа добавлена.", "success")
                return redirect(url_for("admin_panel_regions"))
        from sqlalchemy import func

        region_search = (request.args.get("region_search") or "").strip()
        school_search = (request.args.get("school_search") or "").strip()
        filter_region_id = request.args.get("filter_region_id", type=int)

        regions = Region.query.order_by(Region.name).all()

        regions_q = Region.query
        if region_search:
            # Без func.lower(): SQLite lower/LIKE на не-ASCII может работать непредсказуемо.
            # LIKE в большинстве случаев достаточно (поиск учитывает введенный регистр).
            regions_q = regions_q.filter(Region.name.like(f"%{region_search}%"))
        regions_filtered = regions_q.order_by(Region.name).all()

        schools_q = School.query.order_by(School.name)
        if filter_region_id:
            schools_q = schools_q.filter(School.region_id == filter_region_id)
        if school_search:
            schools_q = schools_q.filter(School.name.like(f"%{school_search}%"))
        schools_filtered = schools_q.all()

        return render_template(
            "admin_panel_regions.html",
            regions=regions,
            regions_filtered=regions_filtered,
            schools_filtered=schools_filtered,
            region_search=region_search,
            school_search=school_search,
            filter_region_id=filter_region_id,
        )


    @app.route("/admin_panel/topics", methods=["GET", "POST"])
    @login_required
    @require_teacher_or_admin
    def admin_panel_topics():
        """Управление темами: добавление, редактирование, удаление. При удалении темы удаляются связанные уроки и тесты."""
        if request.method == "POST":
            action = request.form.get("action")
            if action == "add":
                name = (request.form.get("name") or "").strip()
                if name:
                    db.session.add(Topic(name=name))
                    db.session.commit()
                    flash("Тема добавлена.", "success")
                else:
                    flash("Введите название темы.", "error")
                return redirect(url_for("admin_panel_topics"))
            if action == "edit":
                tid = request.form.get("topic_id", type=int)
                name = (request.form.get("name") or "").strip()
                if tid and name:
                    t = Topic.query.get(tid)
                    if t:
                        t.name = name
                        db.session.commit()
                        flash("Тема сохранена.", "success")
                return redirect(url_for("admin_panel_topics"))
            if action == "delete":
                tid = request.form.get("topic_id", type=int)
                if tid:
                    t = Topic.query.get(tid)
                    if t:
                        db.session.delete(t)
                        db.session.commit()
                        flash("Тема и все связанные уроки и тесты удалены.", "success")
                return redirect(url_for("admin_panel_topics"))
        topics = Topic.query.order_by(Topic.name).all()
        return render_template("admin_panel_topics.html", topics=topics)


    _CARD_RARITIES = ("common", "rare", "epic", "legendary")
    _CARD_RARITY_LABELS = {
        "common": "Обычная",
        "rare": "Редкая",
        "epic": "Эпическая",
        "legendary": "Легендарная",
    }


    @app.route("/admin_panel/cards", methods=["GET", "POST"])
    @login_required
    @require_teacher_or_admin
    def admin_panel_cards():
        """Управление карточками: привязка к уроку (и теме через урок), CRUD."""
        from sqlalchemy.orm import joinedload

        if request.method == "POST":
            action = request.form.get("action")
            if action == "add":
                title = (request.form.get("title") or "").strip()
                description = (request.form.get("description") or "").strip()
                rarity = (request.form.get("rarity") or "common").strip()
                lesson_id = request.form.get("lesson_id", type=int)
                up = request.files.get("file")
                if not title or not description or not lesson_id:
                    flash("Заполните название, описание и выберите урок.", "error")
                elif rarity not in _CARD_RARITIES:
                    flash("Недопустимая редкость.", "error")
                elif not Lesson.query.get(lesson_id):
                    flash("Урок не найден.", "error")
                else:
                    image_filename = _card_save_upload(up)
                    if not image_filename:
                        flash("Загрузите файл изображения (png, jpg, jpeg, webp, gif).", "error")
                    else:
                        db.session.add(
                            Card(
                                title=title,
                                description=description,
                                rarity=rarity,
                                image_filename=image_filename,
                                lesson_id=lesson_id,
                            )
                        )
                        db.session.commit()
                        flash("Карточка добавлена.", "success")
                return redirect(url_for("admin_panel_cards"))
            if action == "edit":
                cid = request.form.get("card_id", type=int)
                title = (request.form.get("title") or "").strip()
                description = (request.form.get("description") or "").strip()
                rarity = (request.form.get("rarity") or "common").strip()
                lesson_id = request.form.get("lesson_id", type=int)
                card = Card.query.get(cid) if cid else None
                if not card:
                    flash("Карточка не найдена.", "error")
                elif not title or not description or not lesson_id:
                    flash("Заполните все поля и выберите урок.", "error")
                elif rarity not in _CARD_RARITIES:
                    flash("Недопустимая редкость.", "error")
                elif not Lesson.query.get(lesson_id):
                    flash("Урок не найден.", "error")
                else:
                    up = request.files.get("file")
                    new_fn = _card_save_upload(up) if up and up.filename else None
                    if new_fn:
                        old_fn = card.image_filename
                        card.image_filename = new_fn
                        _remove_card_image_file(old_fn)
                    card.title = title
                    card.description = description
                    card.rarity = rarity
                    card.lesson_id = lesson_id
                    db.session.commit()
                    flash("Карточка сохранена.", "success")
                return redirect(url_for("admin_panel_cards"))
            if action == "delete":
                cid = request.form.get("card_id", type=int)
                if cid:
                    card = Card.query.get(cid)
                    if card:
                        img = card.image_filename
                        UserCard.query.filter_by(card_id=cid).delete()
                        db.session.delete(card)
                        db.session.commit()
                        _remove_card_image_file(img)
                        flash("Карточка удалена (включая выдачи пользователям).", "success")
                return redirect(url_for("admin_panel_cards"))

        filter_topic_raw = (request.args.get("filter_topic") or "").strip()
        filter_lesson_id = request.args.get("filter_lesson", type=int)

        cards_q = Card.query.options(joinedload(Card.lesson).joinedload(Lesson.theme))
        if filter_topic_raw:
            if filter_topic_raw == "none":
                cards_q = cards_q.join(Lesson, Card.lesson_id == Lesson.id).filter(Lesson.topic_id.is_(None))
            else:
                try:
                    filter_topic_id = int(filter_topic_raw)
                except (TypeError, ValueError):
                    filter_topic_id = None
                if filter_topic_id is not None:
                    cards_q = cards_q.join(Lesson, Card.lesson_id == Lesson.id).filter(Lesson.topic_id == filter_topic_id)
        if filter_lesson_id:
            cards_q = cards_q.filter(Card.lesson_id == filter_lesson_id)

        cards = cards_q.all()
        cards.sort(key=lambda c: (c.lesson.number if c.lesson else 10**6, (c.title or "").lower()))

        topics_lessons: list[dict] = []
        for t in Topic.query.order_by(Topic.name).all():
            les_sorted = sorted(t.lessons, key=lambda x: x.number)
            topics_lessons.append(
                {
                    "id": t.id,
                    "name": t.name,
                    "lessons": [{"id": l.id, "label": f"№{l.number} — {l.topic}"} for l in les_sorted],
                }
            )
        orphans = Lesson.query.filter(Lesson.topic_id.is_(None)).order_by(Lesson.number).all()
        if orphans:
            topics_lessons.append(
                {
                    "id": "none",
                    "name": "Без темы",
                    "lessons": [{"id": l.id, "label": f"№{l.number} — {l.topic}"} for l in orphans],
                }
            )
        topics_lessons_json = json.dumps(topics_lessons, ensure_ascii=False)

        # Данные для модального превью — только вне <table>: <script> внутри таблицы ломает разбор HTML в ряде браузеров.
        cards_preview_by_id = {
            c.id: {
                "title": c.title,
                "description": c.description,
                "image": url_for("static", filename=f"cards/{c.image_filename}"),
                "rarity_label": _CARD_RARITY_LABELS.get(c.rarity, c.rarity),
            }
            for c in cards
        }

        filter_topics = Topic.query.order_by(Topic.name).all()
        if Lesson.query.filter(Lesson.topic_id.is_(None)).first():
            # Признак для опции "Без темы" в фильтре
            has_orphan_lessons = True
        else:
            has_orphan_lessons = False

        if filter_topic_raw == "none":
            filter_lessons = Lesson.query.filter(Lesson.topic_id.is_(None)).order_by(Lesson.number).all()
        elif filter_topic_raw:
            try:
                _ftid = int(filter_topic_raw)
            except (TypeError, ValueError):
                _ftid = None
            filter_lessons = (
                Lesson.query.filter(Lesson.topic_id == _ftid).order_by(Lesson.number).all() if _ftid is not None else []
            )
        else:
            filter_lessons = Lesson.query.order_by(Lesson.number).all()

        return render_template(
            "admin_panel_cards.html",
            cards=cards,
            rarities=_CARD_RARITIES,
            rarity_labels=_CARD_RARITY_LABELS,
            topics_lessons_json=topics_lessons_json,
            cards_preview_by_id=cards_preview_by_id,
            filter_topics=filter_topics,
            filter_lessons=filter_lessons,
            selected_filter_topic=filter_topic_raw,
            selected_filter_lesson=filter_lesson_id,
            has_orphan_lessons=has_orphan_lessons,
        )


    @app.route("/admin_panel/lessons", methods=["GET", "POST"])
    @login_required
    @require_teacher_or_admin
    def admin_panel_lessons():
        """Управление уроками (обучение)."""
        if request.method == "POST":
            action = request.form.get("action")
            if action == "delete":
                lid = request.form.get("lesson_id", type=int)
                if lid:
                    lesson = Lesson.query.get(lid)
                    if lesson:
                        db.session.delete(lesson)
                        db.session.commit()
                        flash("Урок удалён.", "success")
                return redirect(url_for("admin_panel_lessons"))
        topics = Topic.query.order_by(Topic.name).all()
        for t in topics:
            t.lessons_sorted = sorted(t.lessons, key=lambda l: l.number)
        return render_template("admin_panel_lessons.html", topics=topics)


    @app.route("/admin_panel/lessons/add", methods=["GET", "POST"])
    @login_required
    @require_teacher_or_admin
    def admin_panel_lesson_add():
        """Добавление урока."""
        topics = Topic.query.order_by(Topic.name).all()
        if request.method == "POST":
            number = request.form.get("number", type=int)
            topic_name = (request.form.get("topic") or "").strip()
            topic_id = request.form.get("topic_id", type=int)
            if number is None or not topic_name:
                flash("Укажите номер и наименование урока.", "error")
            elif not topic_id:
                flash("Выберите тему.", "error")
            elif Lesson.query.filter_by(number=number).first():
                flash("Урок с таким номером уже существует.", "error")
            else:
                db.session.add(Lesson(number=number, topic=topic_name, topic_id=topic_id))
                db.session.commit()
                flash("Урок добавлен.", "success")
                return redirect(url_for("admin_panel_lessons"))
        return render_template("admin_panel_lesson_edit.html", lesson=None, topics=topics)


    @app.route("/admin_panel/lessons/<int:lesson_id>/edit", methods=["GET", "POST"])
    @login_required
    @require_teacher_or_admin
    def admin_panel_lesson_edit(lesson_id):
        """Редактирование урока."""
        lesson = Lesson.query.get_or_404(lesson_id)
        topics = Topic.query.order_by(Topic.name).all()
        if request.method == "POST":
            number = request.form.get("number", type=int)
            topic_name = (request.form.get("topic") or "").strip()
            topic_id = request.form.get("topic_id", type=int)
            if number is None or not topic_name:
                flash("Укажите номер и наименование урока.", "error")
            elif not topic_id:
                flash("Выберите тему.", "error")
            else:
                other = Lesson.query.filter_by(number=number).first()
                if other and other.id != lesson.id:
                    flash("Урок с таким номером уже существует.", "error")
                else:
                    lesson.number = number
                    lesson.topic = topic_name
                    lesson.topic_id = topic_id
                    db.session.commit()
                    flash("Урок сохранён.", "success")
                    return redirect(url_for("admin_panel_lessons"))
        return render_template("admin_panel_lesson_edit.html", lesson=lesson, topics=topics)


    @app.route("/admin_panel/lessons/<int:lesson_id>/novel", methods=["GET", "POST"])
    @login_required
    @require_teacher_or_admin
    def admin_panel_lesson_novel(lesson_id):
        """Список сцен интерактивной новеллы для урока."""
        from sqlalchemy import func

        lesson = Lesson.query.get_or_404(lesson_id)
        if request.method == "POST":
            action = request.form.get("action")
            if action == "add_scene":
                narrative = (request.form.get("narrative_text") or "").strip()
                short_name = (request.form.get("short_name") or "").strip()
                if not narrative or not short_name:
                    flash("Укажите краткое наименование и текст сцены.", "error")
                    return redirect(url_for("admin_panel_lesson_novel", lesson_id=lesson_id))
                max_ord = db.session.query(func.coalesce(func.max(LessonScene.order_index), 0)).filter(
                    LessonScene.lesson_id == lesson_id
                ).scalar()
                nb = request.form.get("novel_background_id", type=int)
                sl = request.form.get("novel_sprite_left_id", type=int)
                sr = request.form.get("novel_sprite_right_id", type=int)
                sc = LessonScene(
                    lesson_id=lesson_id,
                    order_index=max_ord + 1,
                    short_name=short_name,
                    narrative_text=narrative,
                    novel_background_id=nb or None,
                    novel_sprite_left_id=sl or None,
                    novel_sprite_right_id=sr or None,
                )
                db.session.add(sc)
                db.session.flush()
                db.session.commit()
                flash("Сцена добавлена.", "success")
                return redirect(url_for("admin_panel_lesson_novel_scene", lesson_id=lesson_id, scene_id=sc.id))
            if action == "delete_scene":
                sid = request.form.get("scene_id", type=int)
                if sid:
                    sc = LessonScene.query.get(sid)
                    if sc and sc.lesson_id == lesson_id:
                        db.session.delete(sc)
                        db.session.commit()
                        flash("Сцена удалена.", "success")
                return redirect(url_for("admin_panel_lesson_novel", lesson_id=lesson_id))
        scenes = (
            LessonScene.query.filter_by(lesson_id=lesson_id)
            .order_by(LessonScene.order_index, LessonScene.id)
            .all()
        )
        backgrounds = NovelBackground.query.order_by(NovelBackground.id).all()
        sprites = NovelSprite.query.order_by(NovelSprite.id).all()
        return render_template(
            "admin_panel_lesson_novel.html",
            lesson=lesson,
            scenes=scenes,
            backgrounds=backgrounds,
            sprites=sprites,
        )


    @app.route("/admin_panel/lessons/<int:lesson_id>/novel/scene/<int:scene_id>", methods=["GET", "POST"])
    @login_required
    @require_teacher_or_admin
    def admin_panel_lesson_novel_scene(lesson_id, scene_id):
        """Редактирование сцены и вариантов ответа."""
        lesson = Lesson.query.get_or_404(lesson_id)
        scene = LessonScene.query.get_or_404(scene_id)
        if scene.lesson_id != lesson_id:
            abort(404)
        other_scenes = (
            LessonScene.query.filter_by(lesson_id=lesson_id)
            .order_by(LessonScene.order_index, LessonScene.id)
            .all()
        )
        if request.method == "POST":
            action = request.form.get("action")
            if action == "update_scene":
                sn = (request.form.get("short_name") or "").strip()
                if sn:
                    scene.short_name = sn
                narrative = (request.form.get("narrative_text") or "").strip()
                if narrative:
                    scene.narrative_text = narrative
                oi = request.form.get("order_index", type=int)
                scene.order_index = oi if oi is not None else scene.order_index
                nb = request.form.get("novel_background_id", type=int)
                sl = request.form.get("novel_sprite_left_id", type=int)
                sr = request.form.get("novel_sprite_right_id", type=int)
                scene.novel_background_id = nb or None
                scene.novel_sprite_left_id = sl or None
                scene.novel_sprite_right_id = sr or None
                db.session.commit()
                flash("Сцена сохранена.", "success")
                return redirect(url_for("admin_panel_lesson_novel_scene", lesson_id=lesson_id, scene_id=scene_id))
            if action == "add_choice":
                txt = (request.form.get("choice_text") or "").strip()
                if not txt:
                    flash("Введите текст варианта.", "error")
                    return redirect(url_for("admin_panel_lesson_novel_scene", lesson_id=lesson_id, scene_id=scene_id))
                raw_next = (request.form.get("next_scene_id") or "").strip()
                next_id = int(raw_next) if raw_next.isdigit() else None
                if next_id:
                    nx = LessonScene.query.get(next_id)
                    if not nx or nx.lesson_id != lesson_id:
                        flash("Некорректная следующая сцена.", "error")
                        return redirect(url_for("admin_panel_lesson_novel_scene", lesson_id=lesson_id, scene_id=scene_id))
                db.session.add(
                    SceneChoice(
                        scene_id=scene.id,
                        choice_text=txt,
                        next_scene_id=next_id,
                    )
                )
                db.session.commit()
                flash("Вариант добавлен.", "success")
                return redirect(url_for("admin_panel_lesson_novel_scene", lesson_id=lesson_id, scene_id=scene_id))
            if action == "edit_choice":
                cid = request.form.get("choice_id", type=int)
                txt = (request.form.get("choice_text") or "").strip()
                raw_next = (request.form.get("next_scene_id") or "").strip()
                next_id = int(raw_next) if raw_next.isdigit() else None
                ch = SceneChoice.query.get(cid) if cid else None
                if not ch or ch.scene_id != scene.id:
                    flash("Вариант не найден.", "error")
                    return redirect(url_for("admin_panel_lesson_novel_scene", lesson_id=lesson_id, scene_id=scene_id))
                if not txt:
                    flash("Введите текст варианта.", "error")
                    return redirect(url_for("admin_panel_lesson_novel_scene", lesson_id=lesson_id, scene_id=scene_id))
                if next_id:
                    nx = LessonScene.query.get(next_id)
                    if not nx or nx.lesson_id != lesson_id:
                        flash("Некорректная следующая сцена.", "error")
                        return redirect(url_for("admin_panel_lesson_novel_scene", lesson_id=lesson_id, scene_id=scene_id))

                ch.choice_text = txt
                ch.next_scene_id = next_id
                db.session.commit()
                flash("Вариант сохранён.", "success")
                return redirect(url_for("admin_panel_lesson_novel_scene", lesson_id=lesson_id, scene_id=scene_id))
            if action == "delete_choice":
                cid = request.form.get("choice_id", type=int)
                if cid:
                    ch = SceneChoice.query.get(cid)
                    if ch and ch.scene_id == scene.id:
                        db.session.delete(ch)
                        db.session.commit()
                        flash("Вариант удалён.", "success")
                return redirect(url_for("admin_panel_lesson_novel_scene", lesson_id=lesson_id, scene_id=scene_id))
            if action == "delete_scene":
                db.session.delete(scene)
                db.session.commit()
                flash("Сцена удалена.", "success")
                return redirect(url_for("admin_panel_lesson_novel", lesson_id=lesson_id))
        choices = SceneChoice.query.filter_by(scene_id=scene.id).order_by(SceneChoice.id).all()
        backgrounds = NovelBackground.query.order_by(NovelBackground.id).all()
        sprites = NovelSprite.query.order_by(NovelSprite.id).all()
        return render_template(
            "admin_panel_lesson_novel_scene.html",
            lesson=lesson,
            scene=scene,
            choices=choices,
            other_scenes=other_scenes,
            backgrounds=backgrounds,
            sprites=sprites,
        )


    @app.route("/admin_panel/novel", methods=["GET", "POST"])
    @login_required
    @require_teacher_or_admin
    def admin_panel_novel():
        """Единое управление ассетами новеллы: фоны и спрайты."""
        if request.method == "POST":
            action = request.form.get("action")
            if action == "add_background":
                desc = (request.form.get("background_description") or "").strip()
                up = request.files.get("background_file")
                fn = _novel_save_upload("backgrounds", up)
                if not desc or not fn:
                    flash("Для фона укажите описание и загрузите файл (png, jpg, webp, gif).", "error")
                else:
                    db.session.add(NovelBackground(filename=fn, description=desc))
                    db.session.commit()
                    flash("Фон добавлен.", "success")
                return redirect(url_for("admin_panel_novel"))
            if action == "delete_background":
                bid = request.form.get("background_id", type=int)
                if bid:
                    row = NovelBackground.query.get(bid)
                    if row:
                        fpath = os.path.join(current_app.root_path, "static", "novel", "backgrounds", row.filename)
                        if os.path.isfile(fpath):
                            try:
                                os.remove(fpath)
                            except OSError:
                                pass
                        db.session.delete(row)
                        db.session.commit()
                        flash("Фон удалён.", "success")
                return redirect(url_for("admin_panel_novel"))
            if action == "add_sprite":
                desc = (request.form.get("sprite_description") or "").strip()
                up = request.files.get("sprite_file")
                fn = _novel_save_upload("sprites", up)
                if not desc or not fn:
                    flash("Для спрайта укажите описание и загрузите файл (png, jpg, webp, gif).", "error")
                else:
                    db.session.add(NovelSprite(filename=fn, description=desc))
                    db.session.commit()
                    flash("Спрайт добавлен.", "success")
                return redirect(url_for("admin_panel_novel"))
            if action == "delete_sprite":
                sid = request.form.get("sprite_id", type=int)
                if sid:
                    row = NovelSprite.query.get(sid)
                    if row:
                        fpath = os.path.join(current_app.root_path, "static", "novel", "sprites", row.filename)
                        if os.path.isfile(fpath):
                            try:
                                os.remove(fpath)
                            except OSError:
                                pass
                        db.session.delete(row)
                        db.session.commit()
                        flash("Спрайт удалён.", "success")
                return redirect(url_for("admin_panel_novel"))

        backgrounds = NovelBackground.query.order_by(NovelBackground.id).all()
        sprites = NovelSprite.query.order_by(NovelSprite.id).all()
        return render_template("admin_panel_novel.html", backgrounds=backgrounds, sprites=sprites)


    @app.route("/admin_panel/novel/backgrounds", methods=["GET", "POST"])
    @login_required
    @require_teacher_or_admin
    def admin_panel_novel_backgrounds():
        return redirect(url_for("admin_panel_novel"))


    @app.route("/admin_panel/novel/sprites", methods=["GET", "POST"])
    @login_required
    @require_teacher_or_admin
    def admin_panel_novel_sprites():
        return redirect(url_for("admin_panel_novel"))


    @app.route("/admin_panel/tests", methods=["GET", "POST"])
    @login_required
    @require_teacher_or_admin
    def admin_panel_tests():
        """Список тем и тестов. Добавление нового теста с привязкой к теме."""
        if request.method == "POST":
            action = request.form.get("action")
            if action == "add_test":
                topic_id = request.form.get("topic_id", type=int)
                name = (request.form.get("name") or "").strip()
                if topic_id:
                    t = Test(topic_id=topic_id, name=name or None)
                    db.session.add(t)
                    db.session.commit()
                    flash("Тест добавлен.", "success")
                else:
                    flash("Выберите тему.", "error")
                return redirect(url_for("admin_panel_tests"))
        topics = Topic.query.order_by(Topic.name).all()
        return render_template("admin_panel_tests.html", topics=topics)


    @app.route("/admin_panel/tests/test/<int:test_id>", methods=["GET", "POST"])
    @login_required
    @require_teacher_or_admin
    def admin_panel_tests_test(test_id):
        """Вопросы и ответы теста; смена темы теста."""
        test = Test.query.get_or_404(test_id)
        topics = Topic.query.order_by(Topic.name).all()
        if request.method == "POST":
            action = request.form.get("action")
            if action == "change_topic":
                topic_id = request.form.get("topic_id", type=int)
                if topic_id:
                    test.topic_id = topic_id
                    db.session.commit()
                    flash("Тест привязан к другой теме.", "success")
                return redirect(url_for("admin_panel_tests_test", test_id=test.id))
            if action == "update_settings":
                topic_id = request.form.get("topic_id", type=int)
                duration_minutes = request.form.get("duration_minutes", type=int)
                if topic_id:
                    test.topic_id = topic_id
                if duration_minutes is None or duration_minutes < 1:
                    flash("Укажите корректное время теста (не менее 1 минуты).", "error")
                    return redirect(url_for("admin_panel_tests_test", test_id=test.id))
                test.duration_minutes = duration_minutes
                db.session.commit()
                flash("Настройки теста сохранены.", "success")
                return redirect(url_for("admin_panel_tests_test", test_id=test.id))
            if action == "delete_question":
                qid = request.form.get("question_id", type=int)
                if qid:
                    q = Question.query.get(qid)
                    if q and q.test_id == test.id:
                        db.session.delete(q)
                        db.session.commit()
                        flash("Вопрос удалён.", "success")
                return redirect(url_for("admin_panel_tests_test", test_id=test.id))
            if action == "add_question":
                text = (request.form.get("question_text") or "").strip()
                if text:
                    points = request.form.get("points", type=int)
                    if points is None or points < 0:
                        points = 1
                    q = Question(test_id=test.id, question_text=text, points=points)
                    db.session.add(q)
                    db.session.flush()
                    for key in request.form:
                        if key.startswith("answer_text_"):
                            idx = key.replace("answer_text_", "")
                            correct_key = "answer_correct_" + idx
                            ans_text = (request.form.get(key) or "").strip()
                            is_correct = request.form.get(correct_key) == "1"
                            if ans_text:
                                db.session.add(Answer(question_id=q.id, answer_text=ans_text, is_correct=is_correct))
                    db.session.commit()
                    flash("Вопрос добавлен.", "success")
                return redirect(url_for("admin_panel_tests_test", test_id=test.id))
            if action == "edit_question":
                qid = request.form.get("question_id", type=int)
                if qid:
                    q = Question.query.filter_by(id=qid, test_id=test.id).first()
                    if q:
                        q.question_text = (request.form.get("question_text") or "").strip()
                        pts = request.form.get("points", type=int)
                        if pts is not None and pts >= 0:
                            q.points = pts
                        for ans in q.answers:
                            aid = ans.id
                            ans.answer_text = (request.form.get(f"answer_text_{aid}") or "").strip()
                            ans.is_correct = request.form.get(f"answer_correct_{aid}") == "1"
                        for i in range(10):
                            new_text = (request.form.get(f"answer_text_new_{i}") or "").strip()
                            if new_text:
                                new_correct = request.form.get(f"answer_correct_new_{i}") == "1"
                                db.session.add(Answer(question_id=q.id, answer_text=new_text, is_correct=new_correct))
                        db.session.commit()
                        flash("Вопрос сохранён.", "success")
                return redirect(url_for("admin_panel_tests_test", test_id=test.id))
        from sqlalchemy.orm import joinedload
        questions = Question.query.options(joinedload(Question.answers)).filter_by(test_id=test.id).order_by(Question.id).all()
        return render_template("admin_panel_tests_lesson.html", test=test, lesson=test.lesson, questions=questions, topics=topics)


    @app.route("/admin_panel/students", methods=["GET", "POST"])
    @login_required
    @require_admin
    def admin_panel_students():
        """Все ученики всех школ: просмотр и удаление."""
        if request.method == "POST":
            action = request.form.get("action")
            uid = request.form.get("user_id", type=int)
            if uid and uid != current_user.id:
                u = User.query.get(uid)
                if u and not u.is_teacher and not u.is_admin:
                    if action == "delete":
                        db.session.delete(u)
                        db.session.commit()
                        flash("Пользователь удалён.", "success")
            return redirect(url_for("admin_panel_students"))
        users = User.query.filter(User.is_teacher == False, User.is_admin == False).all()
        users.sort(key=lambda u: ((u.full_name or u.username or "").lower(), (u.username or "").lower()))
        return render_template("admin_panel_students.html", users=users)


    @app.route("/admin_panel/accounts", methods=["GET", "POST"])
    @login_required
    @require_admin
    def admin_panel_accounts():
        """Создание учётных записей (ученик/учитель/админ): роль, ФИО, школа, логин и пароль."""
        regions = Region.query.order_by(Region.name).all()
        schools = School.query.order_by(School.name).all()
        classes = SchoolClass.query.order_by(SchoolClass.name).all()
        edit_id = request.args.get("edit_id", type=int)
        edit_user = None
        if edit_id:
            edit_user = User.query.get(edit_id)
            if edit_user and edit_user.is_admin:
                edit_user = None

        if request.method == "POST":
            action = request.form.get("action")
            if action == "create":
                role = request.form.get("role", "student").strip()
                full_name = (request.form.get("full_name") or "").strip()
                username = (request.form.get("username") or "").strip()
                password = request.form.get("password") or ""
                if role not in {"student", "teacher", "admin"}:
                    flash("Некорректная роль.", "error")
                    return redirect(url_for("admin_panel_accounts"))

                if not full_name or not username or not password:
                    flash("Заполните Ф.И.О., логин и пароль.", "error")
                    return redirect(url_for("admin_panel_accounts"))

                if User.query.filter_by(username=username).first():
                    flash("Пользователь с таким логином уже существует.", "error")
                    return redirect(url_for("admin_panel_accounts"))

                is_admin = role == "admin"
                is_teacher = role == "teacher"
                region_id = None
                school_id = None
                class_id = request.form.get("class_id", type=int)
                if not is_admin:
                    region_id_val = request.form.get("region_id", type=int)
                    if region_id_val:
                        region = Region.query.get(region_id_val)
                        if region:
                            region_id = region.id
                    if region_id is None:
                        flash("Для создания учётной записи необходимо выбрать регион.", "error")
                        return redirect(url_for("admin_panel_accounts"))

                    school_id_val = request.form.get("school_id", type=int)
                    if school_id_val:
                        school = School.query.get(school_id_val)
                        if school:
                            school_id = school.id
                    if school_id is None:
                        flash("Для создания учётной записи необходимо выбрать школу.", "error")
                        return redirect(url_for("admin_panel_accounts"))
                    if school.region_id != region_id:
                        flash("Выбранная школа не относится к указанному региону.", "error")
                        return redirect(url_for("admin_panel_accounts"))
                else:
                    region_id_val = request.form.get("region_id", type=int)
                    if region_id_val and Region.query.get(region_id_val):
                        region_id = region_id_val
                    class_id = None

                if class_id:
                    school_class = SchoolClass.query.get(class_id)
                    if not school_class:
                        flash("Выберите корректный класс.", "error")
                        return redirect(url_for("admin_panel_accounts"))

                u = User(
                    username=username,
                    full_name=full_name,
                    curator_region_id=region_id,
                    school_id=school_id,
                    class_id=class_id,
                    is_teacher=is_teacher,
                    is_admin=is_admin,
                )
                u.set_password(password)
                db.session.add(u)
                db.session.commit()
                flash("Учётная запись создана.", "success")
                return redirect(url_for("admin_panel_accounts"))

            if action == "update":
                uid = request.form.get("user_id", type=int)
                role = (request.form.get("role") or "").strip()
                full_name = (request.form.get("full_name") or "").strip()
                username = (request.form.get("username") or "").strip()
                password = request.form.get("password") or ""
                region_id = request.form.get("region_id", type=int)
                school_id = request.form.get("school_id", type=int)
                class_id = request.form.get("class_id", type=int)

                if role not in {"student", "teacher", "admin"}:
                    flash("Некорректная роль.", "error")
                    return redirect(url_for("admin_panel_accounts", edit_id=uid))

                if not uid or not full_name or not username:
                    flash("Заполните Ф.И.О. и логин.", "error")
                    return redirect(url_for("admin_panel_accounts", edit_id=uid))

                user = User.query.get(uid)
                if not user or user.is_admin:
                    flash("Учётная запись не найдена.", "error")
                    return redirect(url_for("admin_panel_accounts"))

                existing = User.query.filter(User.username == username, User.id != uid).first()
                if existing:
                    flash("Пользователь с таким логином уже существует.", "error")
                    return redirect(url_for("admin_panel_accounts", edit_id=uid))

                is_admin = role == "admin"
                is_teacher = role == "teacher"
                region = Region.query.get(region_id) if region_id else None
                school = School.query.get(school_id) if school_id else None

                if not is_admin:
                    if not region:
                        flash("Выберите корректный регион.", "error")
                        return redirect(url_for("admin_panel_accounts", edit_id=uid))
                    if not school:
                        flash("Выберите корректную школу.", "error")
                        return redirect(url_for("admin_panel_accounts", edit_id=uid))
                    if school.region_id != region.id:
                        flash("Выбранная школа не относится к указанному региону.", "error")
                        return redirect(url_for("admin_panel_accounts", edit_id=uid))

                user.full_name = full_name
                user.username = username
                user.curator_region_id = region.id if region else None
                user.school_id = school.id if school else None
                user.class_id = class_id if not is_admin else None
                user.is_teacher = is_teacher
                user.is_admin = is_admin

                if password.strip():
                    user.set_password(password.strip())

                db.session.commit()
                flash("Учётная запись обновлена.", "success")
                return redirect(url_for("admin_panel_accounts"))

            if action == "delete":
                uid = request.form.get("user_id", type=int)
                if uid and uid != current_user.id:
                    u = User.query.get(uid)
                    if u and not u.is_admin:
                        db.session.delete(u)
                        db.session.commit()
                        flash("Учётная запись удалена.", "success")
                return redirect(url_for("admin_panel_accounts"))

        accounts = User.query.order_by(
            User.is_admin.desc(),
            User.is_teacher.desc(),
            User.username,
        ).all()
        accounts.sort(key=lambda u: (not bool(u.is_admin), not bool(u.is_teacher), (u.full_name or u.username or "").lower(), (u.username or "").lower()))
        return render_template(
            "admin_panel_accounts.html",
            accounts=accounts,
            regions=regions,
            schools=schools,
            classes=classes,
            edit_user=edit_user,
        )


    @app.route("/admin", methods=["GET", "POST"])
    @login_required
    def admin_index():
        if not current_user.is_teacher:
            flash("Доступ только для учителей.", "error")
            return redirect(url_for("menu"))
        if current_user.school_id is None:
            flash("В профиле не указана школа. Укажите школу для доступа к списку пользователей.", "error")
            return redirect(url_for("profile"))

        school_id = current_user.school_id
        classes = classes_for_student_filters(school_id=school_id)

        if request.method == "POST":
            action = request.form.get("action")
            if action == "delete":
                uid = request.form.get("user_id", type=int)
                if uid == current_user.id:
                    flash("Нельзя удалить свою учётную запись.", "error")
                elif uid:
                    u = User.query.filter_by(id=uid, school_id=school_id, is_teacher=False).first()
                    if u:
                        db.session.delete(u)
                        db.session.commit()
                        flash("Пользователь удалён.", "success")
                return redirect(url_for("admin_index", class_id=request.args.get("class_id")))

        class_id = request.args.get("class_id", type=int)

        q = User.query.filter_by(school_id=school_id, is_teacher=False).order_by(User.username)
        if class_id is not None:
            q = q.filter(User.class_id == class_id)
        users = q.all()
        users.sort(key=lambda u: ((u.full_name or u.username or "").lower(), (u.username or "").lower()))

        return render_template(
            "admin.html",
            users=users,
            classes=classes,
            class_id=class_id,
        )
