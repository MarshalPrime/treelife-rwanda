"""Role-based data isolation rules shared across list, detail, and write services.

Access model:
- admin: full read access to all records across the platform (government oversight).
- viewer: read-only aggregate/public view (cannot mutate records).
- field_officer: sees and modifies only farmers, plantings, and activities they registered.
- farmer: sees and modifies only their own household's plantings, forests, and activities.
"""

from __future__ import annotations

import uuid

from sqlalchemy import and_, false, or_, select
from sqlalchemy.orm import Session

from app.domain.errors import DomainError
from app.models.entities import (
    Farmer,
    Forest,
    Harvest,
    IndividualTree,
    PlantingBatch,
    PlantingSite,
    User,
    UserRole,
)


def is_full_scope(user: User | None) -> bool:
    return user is None or user.role in {UserRole.admin.value, UserRole.viewer.value}


def farmer_household_id(db: Session, user: User | None) -> uuid.UUID | None:
    if user is None or user.role != UserRole.farmer.value:
        return None
    return db.scalar(select(Farmer.id).where(Farmer.user_id == user.id))


def farmer_scope(user: User | None):
    if is_full_scope(user):
        return True
    assert user is not None
    if user.role == UserRole.field_officer.value:
        return Farmer.registered_by == user.id
    if user.role == UserRole.farmer.value:
        return Farmer.user_id == user.id
    return false()


def can_access_farmer(user: User | None, farmer: Farmer) -> bool:
    if is_full_scope(user):
        return True
    assert user is not None
    if user.role == UserRole.field_officer.value:
        return farmer.registered_by == user.id
    if user.role == UserRole.farmer.value:
        return farmer.user_id == user.id
    return False


def site_scope(
    user: User | None,
    farmer_id: uuid.UUID | None,
    *,
    allow_shared_nursery: bool = False,
):
    if is_full_scope(user):
        return True
    assert user is not None
    nursery_clause = (
        PlantingSite.site_type == "nursery_holding" if allow_shared_nursery else false()
    )
    if user.role == UserRole.field_officer.value:
        return or_(PlantingSite.registered_by == user.id, nursery_clause)
    if user.role == UserRole.farmer.value:
        own = (
            or_(PlantingSite.farmer_id == farmer_id, PlantingSite.registered_by == user.id)
            if farmer_id is not None
            else PlantingSite.registered_by == user.id
        )
        return or_(own, nursery_clause)
    return false()


def can_access_site(
    db: Session,
    user: User | None,
    site: PlantingSite,
    *,
    allow_shared_nursery: bool = False,
) -> bool:
    if is_full_scope(user):
        return True
    assert user is not None
    if allow_shared_nursery and site.site_type == "nursery_holding":
        return True
    if user.role == UserRole.field_officer.value:
        return site.registered_by == user.id
    if user.role == UserRole.farmer.value:
        farmer_id = farmer_household_id(db, user)
        return site.registered_by == user.id or (
            farmer_id is not None and site.farmer_id == farmer_id
        )
    return False


def planted_scope(model: type, user: User | None, farmer_id: uuid.UUID | None):
    if is_full_scope(user):
        return True
    assert user is not None
    if user.role == UserRole.field_officer.value:
        return model.registered_by == user.id
    if user.role == UserRole.farmer.value:
        if farmer_id is None:
            return model.registered_by == user.id
        own_sites = select(PlantingSite.id).where(PlantingSite.farmer_id == farmer_id)
        return or_(
            model.farmer_id == farmer_id,
            model.registered_by == user.id,
            and_(model.farmer_id.is_(None), model.site_id.in_(own_sites)),
        )
    return false()


def can_access_planted(
    db: Session,
    user: User | None,
    record: IndividualTree | PlantingBatch,
) -> bool:
    if is_full_scope(user):
        return True
    assert user is not None
    if user.role == UserRole.field_officer.value:
        return record.registered_by == user.id
    if user.role == UserRole.farmer.value:
        if record.registered_by == user.id:
            return True
        farmer_id = farmer_household_id(db, user)
        if farmer_id is None:
            return False
        if record.farmer_id == farmer_id:
            return True
        if record.farmer_id is None and record.site_id is not None:
            site = db.get(PlantingSite, record.site_id)
            return site is not None and site.farmer_id == farmer_id
    return False


def forest_scope(user: User | None):
    if is_full_scope(user):
        return True
    assert user is not None
    if user.role in {UserRole.field_officer.value, UserRole.farmer.value}:
        return Forest.registered_by == user.id
    return false()


def can_access_forest(user: User | None, forest: Forest) -> bool:
    if is_full_scope(user):
        return True
    assert user is not None
    if user.role in {UserRole.field_officer.value, UserRole.farmer.value}:
        return forest.registered_by == user.id
    return False


def require_planted_access(
    db: Session,
    user: User | None,
    record: IndividualTree | PlantingBatch,
    label: str = "Record",
) -> None:
    if not can_access_planted(db, user, record):
        raise DomainError(f"{label} was not found.", status_code=404)


def require_site_access(
    db: Session,
    user: User | None,
    site: PlantingSite,
    *,
    allow_shared_nursery: bool = False,
) -> None:
    if not can_access_site(db, user, site, allow_shared_nursery=allow_shared_nursery):
        raise DomainError("Planting site was not found.", status_code=404)


def require_forest_access(user: User | None, forest: Forest) -> None:
    if not can_access_forest(user, forest):
        raise DomainError("Forest was not found.", status_code=404)


def require_farmer_access(user: User | None, farmer: Farmer) -> None:
    if not can_access_farmer(user, farmer):
        raise DomainError("Farmer was not found.", status_code=404)


def scoped_planted_ids(db: Session, user: User | None) -> tuple[set[uuid.UUID], set[uuid.UUID]]:
    farmer_id = farmer_household_id(db, user)
    tree_ids = set(
        db.scalars(
            select(IndividualTree.id).where(planted_scope(IndividualTree, user, farmer_id))
        ).all()
    )
    batch_ids = set(
        db.scalars(
            select(PlantingBatch.id).where(planted_scope(PlantingBatch, user, farmer_id))
        ).all()
    )
    return tree_ids, batch_ids


def can_access_harvest(db: Session, user: User | None, harvest: Harvest) -> bool:
    if is_full_scope(user):
        return True
    assert user is not None
    if harvest.registered_by == user.id:
        return True
    if harvest.tree_id is not None:
        tree = db.get(IndividualTree, harvest.tree_id)
        if tree is not None and can_access_planted(db, user, tree):
            return True
    if harvest.batch_id is not None:
        batch = db.get(PlantingBatch, harvest.batch_id)
        if batch is not None and can_access_planted(db, user, batch):
            return True
    return False


def scoped_harvest_ids(db: Session, user: User | None) -> set[uuid.UUID]:
    if is_full_scope(user) or user is None:
        return set(db.scalars(select(Harvest.id)).all())
    tree_ids, batch_ids = scoped_planted_ids(db, user)
    return set(
        db.scalars(
            select(Harvest.id).where(
                or_(
                    Harvest.registered_by == user.id,
                    Harvest.tree_id.in_(tree_ids),
                    Harvest.batch_id.in_(batch_ids),
                )
            )
        ).all()
    )
