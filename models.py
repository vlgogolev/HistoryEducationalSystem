from datetime import datetime, date
import hashlib
import hmac
from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash
from sqlalchemy.ext.hybrid import hybrid_property
from typing import Optional

from name_crypto import decrypt_value, encrypt_value


db = SQLAlchemy()


def _check_scrypt_hash(password_hash: str, password: str) -> bool:
    """Проверка legacy-хеша формата werkzeug scrypt:* для старых записей БД."""
    try:
        method_part, salt, digest_hex = password_hash.split("$", 2)
        _, n_str, r_str, p_str = method_part.split(":", 3)
        digest_len = len(digest_hex) // 2
        calculated = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt.encode("utf-8"),
            n=int(n_str),
            r=int(r_str),
            p=int(p_str),
            dklen=digest_len,
        ).hex()
        return hmac.compare_digest(calculated, digest_hex)
    except Exception:
        return False


class Region(db.Model):
    """Регионы."""
    __tablename__ = "region"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)

    def __repr__(self) -> str:
        return f"<Region {self.name}>"


class School(db.Model):
    """Школа: наименование, регион, адрес."""
    __tablename__ = "school"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(200), nullable=False)
    region_id = db.Column(db.Integer, db.ForeignKey("region.id"), nullable=True)
    address = db.Column(db.String(300), nullable=True)
    region = db.relationship("Region")

    def __repr__(self) -> str:
        return f"<School {self.name}>"


class SchoolClass(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(10), unique=True, nullable=False)

    def __repr__(self) -> str:
        return f"<SchoolClass {self.name}>"


class Topic(db.Model):
    """Тема: к ней привязаны уроки и тесты."""
    __tablename__ = "topic"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(200), nullable=False)
    lessons = db.relationship("Lesson", back_populates="theme", cascade="all, delete-orphan")
    tests = db.relationship("Test", back_populates="topic", cascade="all, delete-orphan")

    def __repr__(self) -> str:
        return f"<Topic {self.name}>"


class Lesson(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    topic_id = db.Column(db.Integer, db.ForeignKey("topic.id"), nullable=True)
    theme = db.relationship("Topic", back_populates="lessons")
    number = db.Column(db.Integer, nullable=False, unique=True)
    topic = db.Column(db.String(200), nullable=False)  # наименование урока
    # questions перенесены в Test; уроки только для обучения (материал)
    novel_scenes = db.relationship(
        "LessonScene",
        back_populates="lesson",
        cascade="all, delete-orphan",
        order_by="LessonScene.order_index, LessonScene.id",
    )

    def __repr__(self) -> str:
        return f"<Lesson {self.number}: {self.topic}>"


class NovelBackground(db.Model):
    """Фон новеллы: файл в static/novel/backgrounds/ и описание для выбора в админке."""
    __tablename__ = "novel_background"
    id = db.Column(db.Integer, primary_key=True)
    filename = db.Column(db.String(255), nullable=False)
    description = db.Column(db.String(500), nullable=False)

    def __repr__(self) -> str:
        return f"<NovelBackground {self.id}>"


class NovelSprite(db.Model):
    """Спрайт персонажа: файл в static/novel/sprites/ и описание."""
    __tablename__ = "novel_sprite"
    id = db.Column(db.Integer, primary_key=True)
    filename = db.Column(db.String(255), nullable=False)
    description = db.Column(db.String(500), nullable=False)

    def __repr__(self) -> str:
        return f"<NovelSprite {self.id}>"


class LessonScene(db.Model):
    """Сцена интерактивной новеллы внутри урока."""
    __tablename__ = "lesson_scene"
    id = db.Column(db.Integer, primary_key=True)
    lesson_id = db.Column(db.Integer, db.ForeignKey("lesson.id"), nullable=False)
    lesson = db.relationship("Lesson", back_populates="novel_scenes")
    order_index = db.Column(db.Integer, nullable=False, default=0)
    short_name = db.Column(db.String(200), nullable=False, default="")
    narrative_text = db.Column(db.Text, nullable=False)
    novel_background_id = db.Column(
        db.Integer,
        db.ForeignKey("novel_background.id", ondelete="SET NULL"),
        nullable=True,
    )
    novel_sprite_left_id = db.Column(
        db.Integer,
        db.ForeignKey("novel_sprite.id", ondelete="SET NULL"),
        nullable=True,
    )
    novel_sprite_right_id = db.Column(
        db.Integer,
        db.ForeignKey("novel_sprite.id", ondelete="SET NULL"),
        nullable=True,
    )
    novel_background = db.relationship("NovelBackground", foreign_keys=[novel_background_id])
    sprite_left = db.relationship("NovelSprite", foreign_keys=[novel_sprite_left_id])
    sprite_right = db.relationship("NovelSprite", foreign_keys=[novel_sprite_right_id])
    choices = db.relationship(
        "SceneChoice",
        back_populates="scene",
        cascade="all, delete-orphan",
        foreign_keys="SceneChoice.scene_id",
        order_by="SceneChoice.id",
    )

    def __repr__(self) -> str:
        return f"<LessonScene {self.id} L{self.lesson_id}>"


class SceneChoice(db.Model):
    """Вариант ответа на сцене: переход и изменение «Силы армии»."""
    __tablename__ = "scene_choice"
    id = db.Column(db.Integer, primary_key=True)
    scene_id = db.Column(db.Integer, db.ForeignKey("lesson_scene.id"), nullable=False)
    choice_text = db.Column(db.Text, nullable=False)
    next_scene_id = db.Column(
        db.Integer,
        db.ForeignKey("lesson_scene.id", ondelete="SET NULL"),
        nullable=True,
    )
    scene = db.relationship("LessonScene", back_populates="choices", foreign_keys=[scene_id])
    next_scene = db.relationship("LessonScene", foreign_keys=[next_scene_id])

    def __repr__(self) -> str:
        return f"<SceneChoice {self.id}>"


class LessonNovelProgress(db.Model):
    """Текущее состояние прохождения новеллы по уроку для пользователя."""
    __tablename__ = "lesson_novel_progress"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="CASCADE"), nullable=False)
    lesson_id = db.Column(
        db.Integer,
        db.ForeignKey("lesson.id", ondelete="CASCADE"),
        nullable=False,
    )
    current_scene_id = db.Column(
        db.Integer,
        db.ForeignKey("lesson_scene.id", ondelete="SET NULL"),
        nullable=True,
    )
    completed = db.Column(db.Boolean, nullable=False, default=False)
    user = db.relationship("User")
    lesson = db.relationship("Lesson")
    current_scene = db.relationship("LessonScene", foreign_keys=[current_scene_id])
    __table_args__ = (db.UniqueConstraint("user_id", "lesson_id", name="uq_novel_progress_user_lesson"),)


class Test(db.Model):
    """Тест привязан к теме; содержит вопросы."""
    __tablename__ = "test"
    id = db.Column(db.Integer, primary_key=True)
    topic_id = db.Column(db.Integer, db.ForeignKey("topic.id"), nullable=False)
    topic = db.relationship("Topic", back_populates="tests")
    name = db.Column(db.String(200), nullable=True)  # опциональное название теста
    duration_minutes = db.Column(db.Integer, nullable=False, default=30)
    lesson_id = db.Column(db.Integer, db.ForeignKey("lesson.id"), nullable=True)  # опционально: для выдачи карточек по уроку
    lesson = db.relationship("Lesson", backref="test_link")
    questions = db.relationship("Question", back_populates="test", cascade="all, delete-orphan")

    def __repr__(self) -> str:
        return f"<Test {self.id}: {self.name or 'Тест'}>"


class Question(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    test_id = db.Column(db.Integer, db.ForeignKey("test.id"), nullable=True)  # миграция: пока nullable
    question_text = db.Column(db.Text, nullable=False)
    points = db.Column(db.Integer, default=1, nullable=False)
    test = db.relationship("Test", back_populates="questions")
    answers = db.relationship("Answer", back_populates="question", cascade="all, delete-orphan")

    def __repr__(self) -> str:
        return f"<Question {self.id}: {self.question_text[:50]}...>"


class Answer(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    question_id = db.Column(db.Integer, db.ForeignKey("question.id"), nullable=False)
    answer_text = db.Column(db.String(200), nullable=False)
    is_correct = db.Column(db.Boolean, default=False, nullable=False)
    question = db.relationship("Question", back_populates="answers")

    def __repr__(self) -> str:
        return f"<Answer {self.id}: {self.answer_text[:30]}... (correct: {self.is_correct})>"


class QuestionStats(db.Model):
    """Статистика по вопросам: пользователь + вопрос (правильный ответ) + дата."""
    __tablename__ = "question_stats"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    question_id = db.Column(db.Integer, db.ForeignKey("question.id"), nullable=False)
    date = db.Column(db.Date, nullable=False)
    user = db.relationship("User")
    question = db.relationship("Question")
    __table_args__ = (db.UniqueConstraint("user_id", "question_id", name="uq_question_stats_user_question"),)


class TestStats(db.Model):
    """Статистика прохождения теста: пользователь, тест, результат %, время."""
    __tablename__ = "test_stats"
    id = db.Column(db.Integer, primary_key=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    test_id = db.Column(db.Integer, db.ForeignKey("test.id"), nullable=False)
    result_percent = db.Column(db.Float, nullable=False)
    time_minutes = db.Column(db.Float, nullable=False)
    user = db.relationship("User")
    test = db.relationship("Test")


class Achievement(db.Model):
    """Достижения: наименование, описание, баллы, для урока (да/нет)."""
    __tablename__ = "achievement"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    description = db.Column(db.Text, nullable=True)
    points = db.Column(db.Integer, nullable=False, default=0)
    def __repr__(self) -> str:
        return f"<Achievement {self.name}>"


class UserAchievement(db.Model):
    """Достижения пользователя: дата, достижение, урок, пользователь."""
    __tablename__ = "user_achievement"
    id = db.Column(db.Integer, primary_key=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    achievement_id = db.Column(db.Integer, db.ForeignKey("achievement.id"), nullable=False)
    lesson_id = db.Column(db.Integer, db.ForeignKey("lesson.id"), nullable=True)
    user = db.relationship("User")
    achievement = db.relationship("Achievement")
    lesson = db.relationship("Lesson")


class User(db.Model, UserMixin):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    _full_name = db.Column("full_name", db.Text, nullable=True)  # Ф.И.О. (в БД шифруется)
    curator_region_id = db.Column(db.Integer, db.ForeignKey("region.id"), nullable=True)
    curator_region = db.relationship("Region", foreign_keys=[curator_region_id])
    school_id = db.Column(db.Integer, db.ForeignKey("school.id"), nullable=True)
    school = db.relationship("School")
    class_id = db.Column(db.Integer, db.ForeignKey("school_class.id"), nullable=True)
    school_class = db.relationship("SchoolClass")
    is_teacher = db.Column(db.Boolean, default=False, nullable=False)  # Учитель
    is_admin = db.Column(db.Boolean, default=False, nullable=False)  # Администратор

    curated_regions = db.relationship(
        "AdminCuratedRegion",
        back_populates="user",
        cascade="all, delete-orphan",
    )

    @hybrid_property
    def full_name(self) -> Optional[str]:
        return decrypt_value(self._full_name)

    @full_name.setter
    def full_name(self, value: Optional[str]) -> None:
        self._full_name = encrypt_value(value)

    @full_name.expression
    def full_name(cls):
        return cls._full_name

    def set_password(self, password: str) -> None:
        """Сохранить хеш пароля."""
        # Для совместимости с Python 3.6 на хостинге используем pbkdf2.
        self.password_hash = generate_password_hash(password, method="pbkdf2:sha256")

    def check_password(self, password: str) -> bool:
        """Проверить пароль пользователя."""
        try:
            return check_password_hash(self.password_hash, password)
        except ValueError:
            # Старые scrypt-хеши не поддерживаются текущим стеком.
            if self.password_hash.startswith("scrypt:"):
                return _check_scrypt_hash(self.password_hash, password)
            return False

    def __repr__(self) -> str:
        return f"<User {self.username}>"


class AdminCuratedRegion(db.Model):
    """Регионы, которые администратор курирует (для маршрутизации заявок и т.п.)."""
    __tablename__ = "admin_curated_region"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="CASCADE"), nullable=False)
    region_id = db.Column(db.Integer, db.ForeignKey("region.id", ondelete="CASCADE"), nullable=False)
    user = db.relationship("User", back_populates="curated_regions")
    region = db.relationship("Region")

    __table_args__ = (db.UniqueConstraint("user_id", "region_id", name="uq_admin_curated_region_user_region"),)


class Card(db.Model):
    """Карточка по уроку."""
    __tablename__ = "card"
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, nullable=False)
    rarity = db.Column(db.String(20), nullable=False)  # common, rare, epic, legendary
    image_filename = db.Column(db.String(200), nullable=False)
    lesson_id = db.Column(db.Integer, db.ForeignKey("lesson.id"), nullable=False)
    lesson = db.relationship("Lesson")

    def __repr__(self) -> str:
        return f"<Card {self.rarity} {self.title}>"


class UserCard(db.Model):
    """Карточка, полученная пользователем."""
    __tablename__ = "user_card"
    id = db.Column(db.Integer, primary_key=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    card_id = db.Column(db.Integer, db.ForeignKey("card.id"), nullable=False)
    user = db.relationship("User")
    card = db.relationship("Card")

    __table_args__ = (db.UniqueConstraint("user_id", "card_id", name="uq_user_card_user_card"),)


class TeacherApplication(db.Model):
    """Заявка учителя на создание аккаунтов учеников."""
    __tablename__ = "teacher_application"
    id = db.Column(db.Integer, primary_key=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    processed_at = db.Column(db.DateTime, nullable=True)
    sent_to_teacher_at = db.Column(db.DateTime, nullable=True)
    returned_at = db.Column(db.DateTime, nullable=True)
    return_comment = db.Column(db.Text, nullable=True)

    teacher_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    school_id = db.Column(db.Integer, db.ForeignKey("school.id"), nullable=False)

    teacher = db.relationship("User", foreign_keys=[teacher_id])
    school = db.relationship("School", foreign_keys=[school_id])
    items = db.relationship(
        "TeacherApplicationItem",
        back_populates="application",
        cascade="all, delete-orphan",
        order_by="TeacherApplicationItem.id",
    )


class TeacherApplicationItem(db.Model):
    """Одна строка заявки: ФИО ученика + класс; хранит результат обработки (логин/пароль)."""
    __tablename__ = "teacher_application_item"
    id = db.Column(db.Integer, primary_key=True)
    application_id = db.Column(
        db.Integer,
        db.ForeignKey("teacher_application.id", ondelete="CASCADE"),
        nullable=False,
    )

    _student_full_name = db.Column("student_full_name", db.Text, nullable=False)
    class_name = db.Column(db.String(32), nullable=False)

    created_user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    generated_username = db.Column(db.String(80), nullable=True)
    _generated_password = db.Column("generated_password", db.Text, nullable=True)

    application = db.relationship("TeacherApplication", back_populates="items")
    created_user = db.relationship("User", foreign_keys=[created_user_id])

    @hybrid_property
    def student_full_name(self) -> Optional[str]:
        return decrypt_value(self._student_full_name)

    @student_full_name.setter
    def student_full_name(self, value: Optional[str]) -> None:
        self._student_full_name = encrypt_value(value) or ""

    @student_full_name.expression
    def student_full_name(cls):
        return cls._student_full_name

    @hybrid_property
    def generated_password(self) -> Optional[str]:
        return decrypt_value(self._generated_password)

    @generated_password.setter
    def generated_password(self, value: Optional[str]) -> None:
        self._generated_password = encrypt_value(value)

    @generated_password.expression
    def generated_password(cls):
        return cls._generated_password
