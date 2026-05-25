"""Создание таблиц и миграции SQLite при старте приложения."""

from models import (
    db,
    User,
    QuestionStats,
    AdminCuratedRegion,
    NovelBackground,
    NovelSprite,
    TeacherApplicationItem,
)
from name_crypto import is_encrypted_value


def init_db(flask_app):
    """Инициализация базы данных: создание таблиц и заполнение начальными данными."""
    try:
        with flask_app.app_context():
            db.create_all()

            # Миграция: teacher_application.sent_to_teacher_at
            try:
                from sqlalchemy import inspect, text
                inspector = inspect(db.engine)
                if "teacher_application" in inspector.get_table_names():
                    cols = [c["name"] for c in inspector.get_columns("teacher_application")]
                    if "sent_to_teacher_at" not in cols:
                        db.session.execute(text("ALTER TABLE teacher_application ADD COLUMN sent_to_teacher_at DATETIME"))
                        db.session.commit()
                    if "returned_at" not in cols:
                        db.session.execute(text("ALTER TABLE teacher_application ADD COLUMN returned_at DATETIME"))
                        db.session.commit()
                    if "return_comment" not in cols:
                        db.session.execute(text("ALTER TABLE teacher_application ADD COLUMN return_comment TEXT"))
                        db.session.commit()
            except Exception as e:
                print(f"Миграция teacher_application.sent_to_teacher_at: {e}")

            # Миграция: test.duration_minutes
            try:
                from sqlalchemy import inspect, text
                inspector = inspect(db.engine)
                if "test" in inspector.get_table_names():
                    cols = [c["name"] for c in inspector.get_columns("test")]
                    if "duration_minutes" not in cols:
                        db.session.execute(text("ALTER TABLE test ADD COLUMN duration_minutes INTEGER DEFAULT 30 NOT NULL"))
                        db.session.commit()
            except Exception as e:
                print(f"Миграция test.duration_minutes: {e}")

            # Миграция: user.curator_region_id (регион куратора для администратора)
            try:
                from sqlalchemy import inspect, text
                inspector = inspect(db.engine)
                if "user" in inspector.get_table_names():
                    cols = [c["name"] for c in inspector.get_columns("user")]
                    if "curator_region_id" not in cols:
                        db.session.execute(text("ALTER TABLE user ADD COLUMN curator_region_id INTEGER"))
                        db.session.commit()
            except Exception as e:
                print(f"Миграция user.curator_region_id: {e}")

            # Таблица admin_curated_region + перенос региона из профиля админа в список курирования
            try:
                db.create_all()
                from sqlalchemy import inspect
                inspector = inspect(db.engine)
                if "admin_curated_region" in inspector.get_table_names():
                    for u in User.query.filter_by(is_admin=True).all():
                        if getattr(u, "curator_region_id", None):
                            if not AdminCuratedRegion.query.filter_by(
                                user_id=u.id, region_id=u.curator_region_id
                            ).first():
                                db.session.add(
                                    AdminCuratedRegion(user_id=u.id, region_id=u.curator_region_id)
                                )
                    db.session.commit()
            except Exception as e:
                print(f"Миграция admin_curated_region: {e}")
            
            # Миграция: добавление колонки class_id в таблицу user, если её нет
            try:
                from sqlalchemy import inspect, text
                inspector = inspect(db.engine)
                columns = [col['name'] for col in inspector.get_columns('user')]
                if 'class_id' not in columns:
                    print("Добавление колонки class_id в таблицу user...")
                    db.session.execute(text('ALTER TABLE user ADD COLUMN class_id INTEGER'))
                    db.session.commit()
                    print("Колонка class_id добавлена успешно.")
            except Exception as e:
                print(f"Проверка/добавление колонки class_id: {e}")

            # Миграция: новые колонки в user (full_name, school_id, is_teacher)
            try:
                from sqlalchemy import inspect, text
                inspector = inspect(db.engine)
                columns = [col['name'] for col in inspector.get_columns('user')]
                for col_name, col_def in [
                    ('full_name', 'ADD COLUMN full_name VARCHAR(200)'),
                    ('school_id', 'ADD COLUMN school_id INTEGER'),
                    ('is_teacher', 'ADD COLUMN is_teacher INTEGER DEFAULT 0 NOT NULL'),
                    ('is_admin', 'ADD COLUMN is_admin INTEGER DEFAULT 0 NOT NULL'),
                ]:
                    if col_name not in columns:
                        print(f"Добавление колонки {col_name} в таблицу user...")
                        db.session.execute(text(f'ALTER TABLE user {col_def}'))
                        db.session.commit()
            except Exception as e:
                print(f"Миграция user: {e}")

            # Миграция: шифрование персональных данных в заявках/профилях
            try:
                users_to_update = 0
                for u in User.query.all():
                    if u._full_name and not is_encrypted_value(u._full_name):
                        u.full_name = u._full_name
                        users_to_update += 1

                app_items_to_update = 0
                for it in TeacherApplicationItem.query.all():
                    changed = False
                    if it._student_full_name and not is_encrypted_value(it._student_full_name):
                        it.student_full_name = it._student_full_name
                        changed = True
                    if it._generated_password and not is_encrypted_value(it._generated_password):
                        it.generated_password = it._generated_password
                        changed = True
                    if changed:
                        app_items_to_update += 1

                if users_to_update or app_items_to_update:
                    db.session.commit()
                    print(
                        "Миграция шифрования персональных данных: "
                        f"user={users_to_update}, teacher_application_item={app_items_to_update}"
                    )
            except Exception as e:
                print(f"Миграция шифрования персональных данных: {e}")

            # Миграция: поле date в question_stats
            try:
                from sqlalchemy import inspect, text
                inspector = inspect(db.engine)
                if "question_stats" in inspector.get_table_names():
                    cols = [c["name"] for c in inspector.get_columns("question_stats")]
                    if "date" not in cols:
                        db.session.execute(text("ALTER TABLE question_stats ADD COLUMN date DATE"))
                        db.session.commit()
                        from datetime import date as date_type
                        for qs in QuestionStats.query.filter(QuestionStats.date.is_(None)).all():
                            qs.date = date_type.today()
                        db.session.commit()
            except Exception as e:
                print(f"Миграция question_stats.date: {e}")

            # Миграция: поле points в question (баллы за правильный ответ)
            try:
                from sqlalchemy import inspect, text
                inspector = inspect(db.engine)
                if "question" in inspector.get_table_names():
                    cols = [c["name"] for c in inspector.get_columns("question")]
                    if "points" not in cols:
                        db.session.execute(text("ALTER TABLE question ADD COLUMN points INTEGER DEFAULT 1 NOT NULL"))
                        db.session.commit()
            except Exception as e:
                print(f"Миграция question.points: {e}")

            # Миграция: темы (Topic), topic_id в lesson, Test, test_id в question, test_stats
            try:
                from sqlalchemy import inspect, text
                inspector = inspect(db.engine)
                tables = inspector.get_table_names()
                if "topic" not in tables:
                    db.create_all()
                if "lesson" in inspector.get_table_names():
                    lcols = [c["name"] for c in inspector.get_columns("lesson")]
                    if "topic_id" not in lcols:
                        db.session.execute(text("ALTER TABLE lesson ADD COLUMN topic_id INTEGER"))
                        db.session.commit()
                if "question" in inspector.get_table_names():
                    qcols = [c["name"] for c in inspector.get_columns("question")]
                    if "test_id" not in qcols:
                        db.session.execute(text("ALTER TABLE question ADD COLUMN test_id INTEGER"))
                        db.session.commit()
                    # lesson_id мог быть NOT NULL — для миграции делаем nullable через пересоздание не будем, оставим как есть
                if "test_stats" not in tables:
                    db.create_all()
            except Exception as e:
                print(f"Миграция topic/test: {e}")

            # Миграция новеллы: справочники фонов/спрайтов, поля сцены (FK), перенос со старых номеров
            try:
                from sqlalchemy import inspect, text

                db.create_all()
                inspector = inspect(db.engine)
                tables = inspector.get_table_names()
                if "lesson_scene" in tables:
                    lcols = [c["name"] for c in inspector.get_columns("lesson_scene")]
                    alters = []
                    if "short_name" not in lcols:
                        db.session.execute(text("ALTER TABLE lesson_scene ADD COLUMN short_name VARCHAR(200) DEFAULT ''"))
                        alters.append("short_name")
                    if "novel_background_id" not in lcols:
                        db.session.execute(text("ALTER TABLE lesson_scene ADD COLUMN novel_background_id INTEGER"))
                        alters.append("novel_background_id")
                    if "novel_sprite_left_id" not in lcols:
                        db.session.execute(text("ALTER TABLE lesson_scene ADD COLUMN novel_sprite_left_id INTEGER"))
                        alters.append("novel_sprite_left_id")
                    if "novel_sprite_right_id" not in lcols:
                        db.session.execute(text("ALTER TABLE lesson_scene ADD COLUMN novel_sprite_right_id INTEGER"))
                        alters.append("novel_sprite_right_id")
                    if alters:
                        db.session.commit()
                    lcols = [c["name"] for c in inspect(db.engine).get_columns("lesson_scene")]

                    if "background_id" in lcols and "novel_background_id" in lcols:
                        rows = db.session.execute(
                            text(
                                "SELECT id, COALESCE(background_id,0) AS obg, COALESCE(sprite_id,0) AS osp, "
                                "novel_background_id AS nbid FROM lesson_scene"
                            )
                        ).mappings().all()
                        for r in rows:
                            if r["nbid"] is not None:
                                continue
                            obg = int(r["obg"] or 0)
                            osp = int(r["osp"] or 0)
                            nb_row_id = None
                            sl_row_id = None
                            if obg > 0:
                                fn = f"{obg}.png"
                                nb = NovelBackground.query.filter_by(filename=fn).first()
                                if not nb:
                                    nb = NovelBackground(
                                        filename=fn,
                                        description=f"Импортированный фон (бывший №{obg})",
                                    )
                                    db.session.add(nb)
                                    db.session.flush()
                                nb_row_id = nb.id
                            if osp > 0:
                                sfn = f"{osp}.png"
                                ns = NovelSprite.query.filter_by(filename=sfn).first()
                                if not ns:
                                    ns = NovelSprite(
                                        filename=sfn,
                                        description=f"Импортированный спрайт (бывший №{osp})",
                                    )
                                    db.session.add(ns)
                                    db.session.flush()
                                sl_row_id = ns.id
                            db.session.execute(
                                text(
                                    "UPDATE lesson_scene SET novel_background_id = :nb, "
                                    "novel_sprite_left_id = :sl, "
                                    "short_name = CASE WHEN TRIM(COALESCE(short_name, '')) = '' THEN :sn ELSE short_name END "
                                    "WHERE id = :id"
                                ),
                                {
                                    "nb": nb_row_id,
                                    "sl": sl_row_id,
                                    "sn": f"Сцена {r['id']}",
                                    "id": r["id"],
                                },
                            )
                        db.session.commit()

                    db.session.execute(
                        text(
                            "UPDATE lesson_scene SET short_name = 'Сцена ' || CAST(id AS TEXT) "
                            "WHERE TRIM(COALESCE(short_name, '')) = ''"
                        )
                    )
                    db.session.commit()
            except Exception as e:
                print(f"Миграция новеллы (сцены/фоны): {e}")

            # Миграция очистки legacy-структур:
            # - lesson_scene.background_id / lesson_scene.sprite_id
            # - lesson_novel_progress.army_strength
            # - achievement.for_lesson
            # - таблица lesson_stats
            try:
                from sqlalchemy import inspect, text

                inspector = inspect(db.engine)
                tables = set(inspector.get_table_names())

                needs_lesson_scene_rebuild = False
                if "lesson_scene" in tables:
                    lcols = {c["name"] for c in inspector.get_columns("lesson_scene")}
                    needs_lesson_scene_rebuild = ("background_id" in lcols) or ("sprite_id" in lcols)

                needs_progress_rebuild = False
                if "lesson_novel_progress" in tables:
                    pcols = {c["name"] for c in inspector.get_columns("lesson_novel_progress")}
                    needs_progress_rebuild = "army_strength" in pcols

                needs_achievement_rebuild = False
                if "achievement" in tables:
                    acols = {c["name"] for c in inspector.get_columns("achievement")}
                    needs_achievement_rebuild = "for_lesson" in acols

                needs_drop_lesson_stats = "lesson_stats" in tables
                needs_question_rebuild = False
                if "question" in tables:
                    qcols = {c["name"] for c in inspector.get_columns("question")}
                    needs_question_rebuild = "lesson_id" in qcols
                needs_scene_choice_rebuild = False
                if "scene_choice" in tables:
                    sccols = {c["name"] for c in inspector.get_columns("scene_choice")}
                    needs_scene_choice_rebuild = "army_delta" in sccols

                if (
                    needs_lesson_scene_rebuild
                    or needs_progress_rebuild
                    or needs_achievement_rebuild
                    or needs_drop_lesson_stats
                    or needs_question_rebuild
                    or needs_scene_choice_rebuild
                ):
                    db.session.execute(text("PRAGMA foreign_keys=OFF"))

                    if needs_lesson_scene_rebuild:
                        db.session.execute(
                            text(
                                """
                                CREATE TABLE lesson_scene_new (
                                    id INTEGER NOT NULL PRIMARY KEY,
                                    lesson_id INTEGER NOT NULL,
                                    order_index INTEGER NOT NULL DEFAULT 0,
                                    short_name VARCHAR(200) NOT NULL DEFAULT '',
                                    narrative_text TEXT NOT NULL,
                                    novel_background_id INTEGER,
                                    novel_sprite_left_id INTEGER,
                                    novel_sprite_right_id INTEGER,
                                    FOREIGN KEY(lesson_id) REFERENCES lesson (id),
                                    FOREIGN KEY(novel_background_id) REFERENCES novel_background (id) ON DELETE SET NULL,
                                    FOREIGN KEY(novel_sprite_left_id) REFERENCES novel_sprite (id) ON DELETE SET NULL,
                                    FOREIGN KEY(novel_sprite_right_id) REFERENCES novel_sprite (id) ON DELETE SET NULL
                                )
                                """
                            )
                        )
                        db.session.execute(
                            text(
                                """
                                INSERT INTO lesson_scene_new (
                                    id, lesson_id, order_index, short_name, narrative_text,
                                    novel_background_id, novel_sprite_left_id, novel_sprite_right_id
                                )
                                SELECT
                                    id, lesson_id, order_index, short_name, narrative_text,
                                    novel_background_id, novel_sprite_left_id, novel_sprite_right_id
                                FROM lesson_scene
                                """
                            )
                        )
                        db.session.execute(text("DROP TABLE lesson_scene"))
                        db.session.execute(text("ALTER TABLE lesson_scene_new RENAME TO lesson_scene"))

                    if needs_progress_rebuild:
                        db.session.execute(
                            text(
                                """
                                CREATE TABLE lesson_novel_progress_new (
                                    id INTEGER NOT NULL PRIMARY KEY,
                                    user_id INTEGER NOT NULL,
                                    lesson_id INTEGER NOT NULL,
                                    current_scene_id INTEGER,
                                    completed BOOLEAN NOT NULL DEFAULT 0,
                                    CONSTRAINT uq_novel_progress_user_lesson UNIQUE (user_id, lesson_id),
                                    FOREIGN KEY(user_id) REFERENCES user (id) ON DELETE CASCADE,
                                    FOREIGN KEY(lesson_id) REFERENCES lesson (id) ON DELETE CASCADE,
                                    FOREIGN KEY(current_scene_id) REFERENCES lesson_scene (id) ON DELETE SET NULL
                                )
                                """
                            )
                        )
                        db.session.execute(
                            text(
                                """
                                INSERT INTO lesson_novel_progress_new (
                                    id, user_id, lesson_id, current_scene_id, completed
                                )
                                SELECT
                                    id, user_id, lesson_id, current_scene_id, completed
                                FROM lesson_novel_progress
                                """
                            )
                        )
                        db.session.execute(text("DROP TABLE lesson_novel_progress"))
                        db.session.execute(
                            text("ALTER TABLE lesson_novel_progress_new RENAME TO lesson_novel_progress")
                        )

                    if needs_achievement_rebuild:
                        db.session.execute(
                            text(
                                """
                                CREATE TABLE achievement_new (
                                    id INTEGER NOT NULL PRIMARY KEY,
                                    name VARCHAR(100) NOT NULL,
                                    description TEXT,
                                    points INTEGER NOT NULL DEFAULT 0
                                )
                                """
                            )
                        )
                        db.session.execute(
                            text(
                                """
                                INSERT INTO achievement_new (id, name, description, points)
                                SELECT id, name, description, points
                                FROM achievement
                                """
                            )
                        )
                        db.session.execute(text("DROP TABLE achievement"))
                        db.session.execute(text("ALTER TABLE achievement_new RENAME TO achievement"))

                    if needs_drop_lesson_stats:
                        db.session.execute(text("DROP TABLE lesson_stats"))

                    if needs_question_rebuild:
                        db.session.execute(
                            text(
                                """
                                CREATE TABLE question_new (
                                    id INTEGER NOT NULL PRIMARY KEY,
                                    test_id INTEGER,
                                    question_text TEXT NOT NULL,
                                    points INTEGER NOT NULL DEFAULT 1,
                                    FOREIGN KEY(test_id) REFERENCES test (id)
                                )
                                """
                            )
                        )
                        db.session.execute(
                            text(
                                """
                                INSERT INTO question_new (id, test_id, question_text, points)
                                SELECT id, test_id, question_text, points
                                FROM question
                                """
                            )
                        )
                        db.session.execute(text("DROP TABLE question"))
                        db.session.execute(text("ALTER TABLE question_new RENAME TO question"))

                    if needs_scene_choice_rebuild:
                        db.session.execute(
                            text(
                                """
                                CREATE TABLE scene_choice_new (
                                    id INTEGER NOT NULL PRIMARY KEY,
                                    scene_id INTEGER NOT NULL,
                                    choice_text TEXT NOT NULL,
                                    next_scene_id INTEGER,
                                    FOREIGN KEY(scene_id) REFERENCES lesson_scene (id),
                                    FOREIGN KEY(next_scene_id) REFERENCES lesson_scene (id) ON DELETE SET NULL
                                )
                                """
                            )
                        )
                        db.session.execute(
                            text(
                                """
                                INSERT INTO scene_choice_new (id, scene_id, choice_text, next_scene_id)
                                SELECT id, scene_id, choice_text, next_scene_id
                                FROM scene_choice
                                """
                            )
                        )
                        db.session.execute(text("DROP TABLE scene_choice"))
                        db.session.execute(text("ALTER TABLE scene_choice_new RENAME TO scene_choice"))

                    db.session.commit()
                    db.session.execute(text("PRAGMA foreign_keys=ON"))
                    db.session.commit()
                    print("Миграция очистки legacy-структур: выполнено.")
            except Exception as e:
                db.session.rollback()
                try:
                    from sqlalchemy import text

                    db.session.execute(text("PRAGMA foreign_keys=ON"))
                    db.session.commit()
                except Exception:
                    pass
                print(f"Миграция очистки legacy-структур: {e}")

            # Стартовое заполнение данных (сидирование) отключено и удалено.
    except Exception as e:
        print(f"Ошибка при инициализации базы данных: {e}")
        import traceback
        traceback.print_exc()
        
