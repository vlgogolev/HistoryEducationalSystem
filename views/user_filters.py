"""Регионы, школы и классы по фактическим связям с учениками — для выпадающих фильтров."""

from typing import List, Optional

from models import db, Region, School, SchoolClass, User


def _student_clause():
    return (User.is_teacher == False, User.is_admin == False)  # noqa: E712


def regions_for_student_filters() -> List[Region]:
    """Регионы школ, в которых есть хотя бы один ученик."""
    return (
        db.session.query(Region)
        .join(School, School.region_id == Region.id)
        .join(User, User.school_id == School.id)
        .filter(*_student_clause(), School.region_id.isnot(None))
        .distinct()
        .order_by(Region.name)
        .all()
    )


def schools_for_student_filters(region_id: Optional[int] = None) -> List[School]:
    """Школы с хотя бы одним учеником; при region_id — только этот регион."""
    q = (
        db.session.query(School)
        .join(User, User.school_id == School.id)
        .filter(*_student_clause())
        .distinct()
    )
    if region_id is not None:
        q = q.filter(School.region_id == region_id)
    return q.order_by(School.name).all()


def classes_for_student_filters(
    region_id: Optional[int] = None,
    school_id: Optional[int] = None,
) -> List[SchoolClass]:
    """
    Классы, к которым привязаны ученики.
    school_id — только эта школа; иначе region_id — школы региона; иначе все ученики.
    """
    q = (
        db.session.query(SchoolClass)
        .join(User, User.class_id == SchoolClass.id)
        .filter(*_student_clause(), User.class_id.isnot(None))
    )
    if school_id is not None:
        q = q.filter(User.school_id == school_id)
    elif region_id is not None:
        q = q.join(School, User.school_id == School.id).filter(School.region_id == region_id)
    return q.distinct().order_by(SchoolClass.name).all()
