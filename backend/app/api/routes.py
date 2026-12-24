"""HTTP routes for registration, inspection, and the map."""

from __future__ import annotations

import uuid
from datetime import date

import jwt
from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, Response, UploadFile
from fastapi.responses import StreamingResponse
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.deps import (
    get_current_user,
    oauth2_scheme,
    require_admin,
    require_attention,
    require_forest_writer,
    require_staff,
    require_writer,
)
from app.core.security import create_access_token, decode_access_token, verify_password
from app.db.session import SessionLocal, get_db
from app.domain.errors import DomainError
from app.models.entities import Farmer, Forest, PlantingBatch, User
from app.schemas.entities import (
    AuditRead,
    BatchCreate,
    BatchRead,
    BatchUpdate,
    EventCreate,
    EventRead,
    LoginRequest,
    MapResponse,
    OrganizationCreate,
    OrganizationRead,
    Page,
    PlaceList,
    RegisterRequest,
    SiteCreate,
    SiteRead,
    SiteUpdate,
    SpeciesCreate,
    SpeciesRead,
    SpeciesUpdate,
    StatsResponse,
    TokenResponse,
    TreeBiography,
    TreeCreate,
    TreeRead,
    TreeUpdate,
    UserRead,
)
from app.schemas.forests import ForestCreate, ForestRead
from app.schemas.valuechain import (
    AdvisoryCreate,
    AdvisoryRead,
    AgentBoardResponse,
    AnalyticsResponse,
    AssistantReply,
    AssistantRequest,
    CountryOverview,
    DashboardResponse,
    DistributionCreate,
    DistributionRead,
    FarmerCreate,
    FarmerImportPreview,
    FarmerImportResult,
    FarmerLoginCreate,
    FarmerOverview,
    FarmerRead,
    FarmerTreeBrief,
    FarmerUpdate,
    GrowthCreate,
    GrowthRead,
    HarvestCreate,
    HarvestFeedbackCreate,
    HarvestFeedbackRead,
    HarvestForecast,
    HarvestInterestCreate,
    HarvestInterestRead,
    HarvestInterestUpdate,
    HarvestNoticeRead,
    HarvestOffer,
    HarvestOverview,
    HarvestRead,
    LotCreate,
    LotRead,
    MaintenanceCreate,
    MaintenanceRead,
    OfficerOverview,
    ProfilePhotoRead,
    ProfileRead,
    SaleCreate,
    SaleRead,
)
from app.services.assistant import reply as assistant_reply
from app.services.biography import collect_tree_biography
from app.services.dashboard import collect_agent_board
from app.services.discovery import (
    collect_offers,
    create_interest,
    list_interests,
    update_interest,
)
from app.services.farmer_import import (
    build_farmer_template_xlsx,
    import_farmer_document,
    preview_farmer_document,
)
from app.services.forecast import collect_forecast
from app.services.forests import create_forest, get_forest, list_forests, to_read, update_forest
from app.services.harvest import create_feedback, harvest_overview, list_feedback, list_notices
from app.services.locations import child_places
from app.services.mapdata import build_map
from app.services.profile_photo import (
    MEDIA_TYPES,
    delete_profile_photo,
    photo_bytes,
    save_profile_photo,
)
from app.services.registration import (
    collect_stats,
    create_batch,
    create_event,
    create_organization,
    create_site,
    create_species,
    create_tree,
    get_batch,
    get_site,
    get_tree,
    list_audit,
    list_batches,
    list_events,
    list_organizations,
    list_sites,
    list_species,
    list_trees,
    register_account,
    update_batch,
    update_site,
    update_species,
    update_tree,
)
from app.services.serialize import (
    audit_to_read,
    batch_to_read,
    event_to_read,
    organization_to_read,
    site_to_read,
    species_to_read,
    tree_to_read,
)
from app.services.uploads import file_response
from app.services.valuechain import (
    collect_analytics,
    collect_country_overview,
    collect_dashboard,
    collect_farmer_overview,
    collect_officer_overview,
    create_advisory,
    create_distribution,
    create_farmer,
    create_growth,
    create_harvest,
    create_lot,
    create_maintenance,
    create_sale,
    farmer_for_user,
    list_advisories,
    list_distributions,
    list_farmers,
    list_growth,
    list_harvests,
    list_lots,
    list_maintenance,
    list_sales,
    open_farmer_login,
    update_farmer,
)

router = APIRouter()


def mark_created(response: Response, replay: bool) -> None:
    if replay:
        response.status_code = 200
        response.headers["X-Idempotent-Replay"] = "true"
    else:
        response.status_code = 201


def issue_token(db: Session, email: str, password: str) -> TokenResponse:
    user = db.scalar(select(User).where(User.email == email.strip().lower()))
    if user is None or not user.is_active or not verify_password(password, user.password_hash):
        raise HTTPException(status_code=401, detail="Those credentials were not recognized.")
    token, expires_in = create_access_token(user.id, user.role)
    return TokenResponse(
        access_token=token,
        expires_in=expires_in,
        role=user.role,
        full_name=user.full_name,
    )


@router.get("/health")
def health(db: Session = Depends(get_db)) -> dict:
    try:
        db.execute(text("SELECT 1"))
        postgis = db.execute(text("SELECT PostGIS_Version()")).scalar_one()
    except Exception as exc:
        from app.db.bootstrap import database_failure

        raise DomainError(
            f"Database is unavailable ({database_failure(exc)}).",
            status_code=503,
        ) from exc
    return {"status": "ok", "database": "ok", "postgis": postgis}


@router.post("/auth/register", response_model=UserRead, status_code=201)
def register(payload: RegisterRequest, db: Session = Depends(get_db)) -> UserRead:
    account = register_account(db, payload)
    farmer_id = db.scalar(select(Farmer.id).where(Farmer.user_id == account.id))
    return UserRead(
        id=account.id,
        email=account.email,
        full_name=account.full_name,
        role=account.role,
        organization_id=account.organization_id,
        is_active=account.is_active,
        farmer_id=farmer_id,
    )


@router.post("/auth/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    return issue_token(db, payload.email, payload.password)


@router.post("/auth/token", response_model=TokenResponse)
def login_form(
    form: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
) -> TokenResponse:
    return issue_token(db, form.username, form.password)


@router.get("/auth/me", response_model=UserRead)
def me(db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> UserRead:
    from app.services.carbon import carbon_status

    farmer_id = db.scalar(select(Farmer.id).where(Farmer.user_id == user.id))
    monitoring = carbon_status(db, user.id) if user.role == "field_officer" else "not_requested"
    return UserRead(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
        organization_id=user.organization_id,
        is_active=user.is_active,
        farmer_id=farmer_id,
        profile_photo_at=user.profile_photo_at,
        carbon_monitoring=monitoring,
    )


@router.get("/stats", response_model=StatsResponse)
def stats(db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> StatsResponse:
    return collect_stats(db, user)


@router.get("/organizations", response_model=list[OrganizationRead])
def get_organizations(
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> list[OrganizationRead]:
    return [organization_to_read(org) for org in list_organizations(db)]


@router.post("/organizations", response_model=OrganizationRead, status_code=201)
def post_organization(
    payload: OrganizationCreate,
    db: Session = Depends(get_db),
    user: User = Depends(require_writer),
) -> OrganizationRead:
    return organization_to_read(create_organization(db, user, payload))


@router.get("/species", response_model=list[SpeciesRead])
def get_species(
    q: str | None = Query(default=None, max_length=200),
    approved: bool = Query(default=False),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> list[SpeciesRead]:
    return [species_to_read(item) for item in list_species(db, q, approved=approved)]


@router.post("/species", response_model=SpeciesRead, status_code=201)
def post_species(
    payload: SpeciesCreate,
    db: Session = Depends(get_db),
    user: User = Depends(require_admin),
) -> SpeciesRead:
    return species_to_read(create_species(db, user, payload))


@router.patch("/species/{species_id}", response_model=SpeciesRead)
def patch_species(
    species_id: uuid.UUID,
    payload: SpeciesUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(require_admin),
) -> SpeciesRead:
    return species_to_read(update_species(db, user, species_id, payload))


@router.get("/locations", response_model=PlaceList)
def get_locations(
    province: str | None = Query(default=None, max_length=120),
    district: str | None = Query(default=None, max_length=120),
    sector: str | None = Query(default=None, max_length=120),
    cell: str | None = Query(default=None, max_length=120),
    _: User = Depends(get_current_user),
) -> PlaceList:
    level, places = child_places(province, district, sector, cell)
    return PlaceList(level=level, places=places)


@router.get("/sites", response_model=Page[SiteRead])
def get_sites(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    q: str | None = Query(default=None, max_length=200),
    status: str | None = Query(default=None, max_length=32),
    province: str | None = Query(default=None, max_length=120),
    district: str | None = Query(default=None, max_length=120),
    organization_id: uuid.UUID | None = None,
    has_coordinates: bool | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> Page[SiteRead]:
    rows, total = list_sites(
        db,
        page=page,
        page_size=page_size,
        query=q,
        status=status,
        province=province,
        district=district,
        organization_id=organization_id,
        has_coordinates=has_coordinates,
        user=user,
    )
    return Page(
        items=[site_to_read(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post("/sites", response_model=SiteRead, status_code=201)
def post_site(
    payload: SiteCreate,
    response: Response,
    db: Session = Depends(get_db),
    user: User = Depends(require_writer),
) -> SiteRead:
    site, replay = create_site(db, user, payload)
    mark_created(response, replay)
    return site_to_read(site)


@router.get("/sites/{site_id}", response_model=SiteRead)
def get_site_by_id(
    site_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> SiteRead:
    return site_to_read(get_site(db, site_id, user=user))


@router.patch("/sites/{site_id}", response_model=SiteRead)
def patch_site(
    site_id: uuid.UUID,
    payload: SiteUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(require_writer),
) -> SiteRead:
    return site_to_read(update_site(db, user, site_id, payload))


def _planted_filters(
    q: str | None,
    site_id: uuid.UUID | None,
    species_id: uuid.UUID | None,
    category: str | None,
    status: str | None,
    has_coordinates: bool | None,
    page: int,
    page_size: int,
) -> dict:
    return {
        "page": page,
        "page_size": page_size,
        "query": q,
        "site_id": site_id,
        "species_id": species_id,
        "category": category,
        "status": status,
        "has_coordinates": has_coordinates,
    }


@router.get("/trees", response_model=Page[TreeRead])
def get_trees(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    q: str | None = Query(default=None, max_length=200),
    site_id: uuid.UUID | None = None,
    species_id: uuid.UUID | None = None,
    category: str | None = Query(default=None, max_length=40),
    status: str | None = Query(default=None, max_length=32),
    has_coordinates: bool | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> Page[TreeRead]:
    rows, total = list_trees(
        db,
        user=user,
        **_planted_filters(
            q, site_id, species_id, category, status, has_coordinates, page, page_size
        ),
    )
    return Page(
        items=[tree_to_read(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post("/trees", response_model=TreeRead, status_code=201)
def post_tree(
    payload: TreeCreate,
    response: Response,
    db: Session = Depends(get_db),
    user: User = Depends(require_writer),
) -> TreeRead:
    tree, replay = create_tree(db, user, payload)
    mark_created(response, replay)
    return tree_to_read(tree)


@router.get("/trees/{tree_id}/biography", response_model=TreeBiography)
def get_tree_biography(
    tree_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> TreeBiography:
    return TreeBiography(tree_id=tree_id, entries=collect_tree_biography(db, user, tree_id))


@router.get("/trees/{tree_id}", response_model=TreeRead)
def get_tree_by_id(
    tree_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> TreeRead:
    return tree_to_read(get_tree(db, tree_id, user=user))


@router.patch("/trees/{tree_id}", response_model=TreeRead)
def patch_tree(
    tree_id: uuid.UUID,
    payload: TreeUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(require_writer),
) -> TreeRead:
    return tree_to_read(update_tree(db, user, tree_id, payload))


@router.get("/batches", response_model=Page[BatchRead])
def get_batches(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    q: str | None = Query(default=None, max_length=200),
    site_id: uuid.UUID | None = None,
    species_id: uuid.UUID | None = None,
    category: str | None = Query(default=None, max_length=40),
    status: str | None = Query(default=None, max_length=32),
    has_coordinates: bool | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> Page[BatchRead]:
    rows, total = list_batches(
        db,
        user=user,
        **_planted_filters(
            q, site_id, species_id, category, status, has_coordinates, page, page_size
        ),
    )
    return Page(
        items=[batch_to_read(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post("/batches", response_model=BatchRead, status_code=201)
def post_batch(
    payload: BatchCreate,
    response: Response,
    db: Session = Depends(get_db),
    user: User = Depends(require_writer),
) -> BatchRead:
    batch, replay = create_batch(db, user, payload)
    mark_created(response, replay)
    return batch_to_read(batch)


@router.get("/batches/{batch_id}", response_model=BatchRead)
def get_batch_by_id(
    batch_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> BatchRead:
    return batch_to_read(get_batch(db, batch_id, user=user))


@router.patch("/batches/{batch_id}", response_model=BatchRead)
def patch_batch(
    batch_id: uuid.UUID,
    payload: BatchUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(require_writer),
) -> BatchRead:
    return batch_to_read(update_batch(db, user, batch_id, payload))


@router.get("/events", response_model=Page[EventRead])
def get_events(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    tree_id: uuid.UUID | None = None,
    batch_id: uuid.UUID | None = None,
    site_id: uuid.UUID | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> Page[EventRead]:
    rows, total = list_events(
        db,
        page=page,
        page_size=page_size,
        tree_id=tree_id,
        batch_id=batch_id,
        site_id=site_id,
        user=user,
    )
    return Page(
        items=[event_to_read(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post("/events", response_model=EventRead, status_code=201)
def post_event(
    payload: EventCreate,
    response: Response,
    db: Session = Depends(get_db),
    user: User = Depends(require_writer),
) -> EventRead:
    event, replay = create_event(db, user, payload)
    mark_created(response, replay)
    return event_to_read(event)


@router.get("/forests", response_model=Page[ForestRead])
def get_forests(
    q: str | None = Query(default=None, max_length=200),
    distribution: str | None = Query(default=None, pattern="^(natural|rows|clusters|mixed)$"),
    status: str | None = Query(default=None, pattern="^(surviving|stressed|dead|unknown)$"),
    species_id: uuid.UUID | None = None,
    district: str | None = Query(default=None, max_length=120),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10, ge=1, le=50),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> Page[ForestRead]:
    rows, total = list_forests(
        db,
        query=q,
        distribution=distribution,
        status=status,
        species_id=species_id,
        district=district,
        page=page,
        page_size=page_size,
        user=user,
    )
    return Page(items=[to_read(row) for row in rows], total=total, page=page, page_size=page_size)


@router.post("/forests", response_model=ForestRead, status_code=201)
def post_forest(
    payload: ForestCreate,
    response: Response,
    db: Session = Depends(get_db),
    user: User = Depends(require_forest_writer),
) -> ForestRead:
    row, replay = create_forest(db, user, payload)
    mark_created(response, replay)
    return to_read(row)


@router.get("/forests/{forest_id}", response_model=ForestRead)
def get_one_forest(
    forest_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> ForestRead:
    return to_read(get_forest(db, forest_id, user=user))


@router.put("/forests/{forest_id}", response_model=ForestRead)
def put_forest(
    forest_id: uuid.UUID,
    payload: ForestCreate,
    db: Session = Depends(get_db),
    user: User = Depends(require_forest_writer),
) -> ForestRead:
    return to_read(update_forest(db, user, forest_id, payload))


@router.get("/map", response_model=MapResponse)
def get_map(
    kind: str | None = Query(default=None, pattern="^(site|tree|batch|forest|all)$"),
    species_id: uuid.UUID | None = None,
    category: str | None = Query(default=None, max_length=40),
    status: str | None = Query(default=None, max_length=32),
    q: str | None = Query(default=None, max_length=200),
    district: str | None = Query(default=None, max_length=120),
    farmer_id: uuid.UUID | None = None,
    entered_by: uuid.UUID | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> MapResponse:
    # The map is a shared UI, but its records still follow the same scope as
    # the dashboard. Never rely on the browser hiding a farmer or officer's
    # filters: enforce the scope before building GeoJSON. An officer may still
    # narrow that scope to one household.
    forest_registered_by: uuid.UUID | None = None
    if user.role == "field_officer":
        entered_by = user.id
    elif user.role == "farmer":
        entered_by = None
        forest_registered_by = user.id
        farmer_id = db.scalar(select(Farmer.id).where(Farmer.user_id == user.id))
        if farmer_id is None:
            return MapResponse(features=[], unlocated=[], truncated=False)

    result = build_map(
        db,
        kind=kind,
        species_id=species_id,
        category=category,
        status=status,
        query=q,
        district=district,
        farmer_id=farmer_id,
        entered_by=entered_by,
        forest_registered_by=forest_registered_by,
    )
    if user.role == "viewer":
        # Public map labels should not disclose household names or exact
        # record codes. The geometry is still useful for programme coverage.
        for feature in result.features:
            if feature.properties.kind == "forest":
                continue
            feature.properties.title = feature.properties.species_common_name or "Planting site"
            feature.properties.subtitle = district or "Rwanda"
            feature.properties.public_code = "Programme record"
        for record in result.unlocated:
            record.title = "Record without coordinates"
            record.public_code = "Programme record"
    return result


def _farmer_extra_trees(
    db: Session, rows: list[Farmer], viewer: User
) -> tuple[dict[uuid.UUID, int], dict[uuid.UUID, int]]:
    batch_totals: dict[uuid.UUID, int] = {}
    farmer_ids = [row.id for row in rows]
    if farmer_ids:
        batch_stmt = (
            select(PlantingBatch.farmer_id, func.coalesce(func.sum(PlantingBatch.quantity), 0))
            .where(PlantingBatch.farmer_id.in_(farmer_ids))
            .group_by(PlantingBatch.farmer_id)
        )
        if viewer.role == "field_officer":
            batch_stmt = batch_stmt.where(PlantingBatch.registered_by == viewer.id)
        batch_totals = {fid: int(total) for fid, total in db.execute(batch_stmt) if fid is not None}
    forest_totals: dict[uuid.UUID, int] = {}
    if viewer.role != "field_officer":
        user_ids = [row.user_id for row in rows if row.user_id is not None]
        if user_ids:
            forest_stmt = (
                select(Forest.registered_by, func.coalesce(func.sum(Forest.estimated_trees), 0))
                .where(Forest.registered_by.in_(user_ids))
                .group_by(Forest.registered_by)
            )
            forest_totals = {
                uid: int(total) for uid, total in db.execute(forest_stmt) if uid is not None
            }
    return batch_totals, forest_totals


def _farmer(
    row,
    viewer: User,
    *,
    batch_trees: int = 0,
    forest_trees: int = 0,
) -> FarmerRead:
    trees = list(row.trees)
    if viewer.role == "field_officer":
        trees = [tree for tree in trees if tree.registered_by == viewer.id]
    trees.sort(key=lambda tree: tree.planting_date, reverse=True)
    return FarmerRead(
        id=row.id,
        public_code=row.public_code,
        display_name=row.display_name,
        organization_id=row.organization_id,
        organization_name=row.organization.name if row.organization else None,
        province=row.province,
        district=row.district,
        sector=row.sector,
        cell=row.cell,
        village=row.village,
        isibo=row.isibo,
        household=row.household,
        phone=row.phone,
        supplier_type=row.supplier_type,
        species_name=row.species_name,
        variety_name=row.variety_name,
        area_hectares=row.area_hectares,
        healthy_tree_count=row.healthy_tree_count,
        notes=row.notes,
        data_origin=row.data_origin,
        registered_by=row.registered_by,
        registered_by_name=row.registrar.full_name if row.registrar else None,
        registered_by_role=row.registrar.role if row.registrar else None,
        self_registered=bool(
            (row.user_id is not None and row.registered_by == row.user_id)
            or (row.registrar is not None and row.registrar.role == "farmer")
        ),
        registered_at=row.registered_at,
        site_count=len(row.sites),
        tree_count=len(trees),
        batch_trees=batch_trees,
        forest_trees=forest_trees,
        total_trees=len(trees) + batch_trees + forest_trees,
        trees=[
            FarmerTreeBrief(
                id=tree.id,
                public_code=tree.public_code,
                species_common_name=tree.species.common_name if tree.species else None,
                category=tree.category,
                planting_date=tree.planting_date,
                status=tree.status,
                has_coordinates=tree.latitude is not None and tree.longitude is not None,
            )
            for tree in trees
        ],
        has_login=row.user_id is not None,
    )


def _farmers_read(db: Session, rows: list[Farmer], viewer: User) -> list[FarmerRead]:
    batch_totals, forest_totals = _farmer_extra_trees(db, rows, viewer)
    return [
        _farmer(
            row,
            viewer,
            batch_trees=batch_totals.get(row.id, 0),
            forest_trees=forest_totals.get(row.user_id, 0) if row.user_id else 0,
        )
        for row in rows
    ]


def _profile_read(name: str, source, user: User) -> ProfileRead:
    return ProfileRead(
        display_name=name,
        phone=source.phone,
        province=source.province,
        district=source.district,
        sector=source.sector,
        cell=source.cell,
        village=source.village,
        isibo=source.isibo,
        household=source.household,
        profile_photo_at=user.profile_photo_at,
    )


def _require_profile_role(user: User) -> None:
    if user.role not in {"farmer", "field_officer"}:
        raise DomainError("This profile is for a farmer or field officer.", status_code=403)


@router.get("/profile", response_model=ProfileRead)
def get_profile(
    db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> ProfileRead:
    _require_profile_role(user)
    if user.role == "farmer":
        farmer = _own_farmer(db, user)
        return _profile_read(farmer.display_name, farmer, user)
    return _profile_read(user.full_name, user, user)


@router.patch("/profile", response_model=ProfileRead)
def patch_profile(
    payload: FarmerUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> ProfileRead:
    _require_profile_role(user)
    if user.role == "farmer":
        farmer = _own_farmer(db, user)
        update_farmer(db, user, farmer.id, payload)
        if payload.display_name:
            user.full_name = payload.display_name
            db.commit()
            db.refresh(farmer)
        return _profile_read(farmer.display_name, farmer, user)
    data = payload.model_dump(exclude_unset=True)
    if data.get("display_name"):
        user.full_name = data.pop("display_name")
    for key, value in data.items():
        if hasattr(user, key):
            setattr(user, key, value)
    db.commit()
    db.refresh(user)
    return _profile_read(user.full_name, user, user)


@router.post("/profile/photo", response_model=ProfilePhotoRead)
def post_profile_photo(
    file: UploadFile = File(),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> ProfilePhotoRead:
    _require_profile_role(user)
    save_profile_photo(db, user, file.file.read(2 * 1024 * 1024 + 1))
    return ProfilePhotoRead(profile_photo_at=user.profile_photo_at)


@router.delete("/profile/photo", status_code=204)
def delete_profile_photo_route(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> Response:
    _require_profile_role(user)
    delete_profile_photo(db, user)
    return Response(status_code=204)


@router.get("/profile/photo")
def get_profile_photo(user: User = Depends(get_current_user)) -> Response:
    _require_profile_role(user)
    data = photo_bytes(user)
    if data is None:
        raise DomainError("No profile photo is saved.", status_code=404)
    return file_response(data, MEDIA_TYPES[user.profile_photo_ext])


def _own_farmer(db: Session, user: User):
    if user.role != "farmer":
        raise DomainError("This profile is for a smallholder account.", status_code=403)
    farmer = farmer_for_user(db, user.id)
    if farmer is None:
        raise DomainError("Your account is not linked to a household record.", status_code=404)
    return farmer


@router.get("/farmers/template")
def get_farmers_template(_: User = Depends(require_writer)) -> Response:
    data = build_farmer_template_xlsx()
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": 'attachment; filename="treelife-farmers-template.xlsx"',
            "Cache-Control": "private, no-store",
        },
    )


@router.post("/farmers/import/preview", response_model=FarmerImportPreview)
async def post_farmers_import_preview(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    _: User = Depends(require_writer),
) -> FarmerImportPreview:
    raw = await file.read()
    rows = preview_farmer_document(db, file.filename or "", raw)
    valid_count = sum(1 for row in rows if row.valid)
    return FarmerImportPreview(
        total_rows=len(rows),
        valid_count=valid_count,
        invalid_count=len(rows) - valid_count,
        rows=rows,
    )


@router.post("/farmers/import", response_model=FarmerImportResult, status_code=201)
async def post_farmers_import(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    user: User = Depends(require_writer),
) -> FarmerImportResult:
    raw = await file.read()
    created, skipped = import_farmer_document(db, user, file.filename or "", raw)
    created_ids = {item.id for item in created}
    loaded = [item for item in list_farmers(db) if item.id in created_ids]
    by_id = {item.id: item for item in loaded}
    ordered_rows = [by_id[item.id] for item in created if item.id in by_id]
    ordered = _farmers_read(db, ordered_rows, user)
    return FarmerImportResult(
        created_count=len(ordered),
        skipped_count=len(skipped),
        created=ordered,
        skipped=skipped,
    )


@router.get("/farmers/me", response_model=FarmerRead)
def get_my_farmer(
    db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> FarmerRead:
    farmer = _own_farmer(db, user)
    loaded = next(item for item in list_farmers(db) if item.id == farmer.id)
    return _farmers_read(db, [loaded], user)[0]


@router.patch("/farmers/me", response_model=FarmerRead)
def patch_my_farmer(
    payload: FarmerUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> FarmerRead:
    farmer = _own_farmer(db, user)
    update_farmer(db, user, farmer.id, payload)
    if payload.display_name:
        user.full_name = payload.display_name
        db.commit()
    loaded = next(item for item in list_farmers(db) if item.id == farmer.id)
    return _farmers_read(db, [loaded], user)[0]


@router.get("/farmers", response_model=list[FarmerRead])
def get_farmers(
    db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> list[FarmerRead]:
    return _farmers_read(db, list_farmers(db, user=user), user)


@router.post("/farmers", response_model=FarmerRead, status_code=201)
def post_farmer(
    payload: FarmerCreate,
    response: Response,
    db: Session = Depends(get_db),
    user: User = Depends(require_writer),
) -> FarmerRead:
    row, replay = create_farmer(db, user, payload)
    mark_created(response, replay)
    loaded = next(item for item in list_farmers(db) if item.id == row.id)
    return _farmers_read(db, [loaded], user)[0]


@router.patch("/farmers/{farmer_id}", response_model=FarmerRead)
def patch_farmer(
    farmer_id: uuid.UUID,
    payload: FarmerUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(require_writer),
) -> FarmerRead:
    update_farmer(db, user, farmer_id, payload)
    loaded = next(item for item in list_farmers(db) if item.id == farmer_id)
    return _farmers_read(db, [loaded], user)[0]


@router.post("/farmers/{farmer_id}/login", response_model=UserRead, status_code=201)
def post_farmer_login(
    farmer_id: uuid.UUID,
    payload: FarmerLoginCreate,
    db: Session = Depends(get_db),
    user: User = Depends(require_staff),
) -> UserRead:
    account = open_farmer_login(db, user, farmer_id, payload)
    return UserRead(
        id=account.id,
        email=account.email,
        full_name=account.full_name,
        role=account.role,
        organization_id=account.organization_id,
        is_active=account.is_active,
        farmer_id=farmer_id,
    )


@router.get("/seedling-lots", response_model=list[LotRead])
def get_lots(db: Session = Depends(get_db), _: User = Depends(get_current_user)) -> list[LotRead]:
    return [
        LotRead(
            id=row.id,
            public_code=row.public_code,
            nursery_site_id=row.nursery_site_id,
            nursery_site_name=row.nursery_site.name if row.nursery_site else None,
            species_id=row.species_id,
            species_common_name=row.species.common_name if row.species else None,
            quantity_produced=row.quantity_produced,
            quantity_remaining=row.quantity_remaining,
            produced_on=row.produced_on,
            notes=row.notes,
            data_origin=row.data_origin,
        )
        for row in list_lots(db)
    ]


@router.post("/seedling-lots", response_model=LotRead, status_code=201)
def post_lot(
    payload: LotCreate,
    response: Response,
    db: Session = Depends(get_db),
    user: User = Depends(require_writer),
) -> LotRead:
    row, replay = create_lot(db, user, payload)
    mark_created(response, replay)
    return next(item for item in get_lots(db) if item.id == row.id)


@router.get("/distributions", response_model=list[DistributionRead])
def get_distributions(
    db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> list[DistributionRead]:
    return [
        DistributionRead(
            id=row.id,
            public_code=row.public_code,
            seedling_lot_id=row.seedling_lot_id,
            lot_code=row.seedling_lot.public_code if row.seedling_lot else None,
            destination_site_id=row.destination_site_id,
            destination_site_name=row.destination_site.name if row.destination_site else None,
            farmer_id=row.farmer_id,
            farmer_name=row.farmer.display_name if row.farmer else None,
            quantity=row.quantity,
            distributed_on=row.distributed_on,
            notes=row.notes,
            data_origin=row.data_origin,
        )
        for row in list_distributions(db, user=user)
    ]


@router.post("/distributions", response_model=DistributionRead, status_code=201)
def post_distribution(
    payload: DistributionCreate,
    response: Response,
    db: Session = Depends(get_db),
    user: User = Depends(require_writer),
) -> DistributionRead:
    row, replay = create_distribution(db, user, payload)
    mark_created(response, replay)
    return next(item for item in get_distributions(db, user) if item.id == row.id)


def _target_code(row) -> str | None:
    if getattr(row, "tree", None) is not None:
        return row.tree.public_code
    if getattr(row, "batch", None) is not None:
        return row.batch.public_code
    if getattr(row, "site", None) is not None:
        return row.site.public_code
    return None


@router.get("/growth", response_model=list[GrowthRead])
def get_growth(
    db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> list[GrowthRead]:
    return [
        GrowthRead(
            id=row.id,
            public_code=row.public_code,
            tree_id=row.tree_id,
            batch_id=row.batch_id,
            target_code=_target_code(row),
            measured_on=row.measured_on,
            height_m=row.height_m,
            dbh_cm=row.dbh_cm,
            survival_count=row.survival_count,
            notes=row.notes,
            data_origin=row.data_origin,
        )
        for row in list_growth(db, user=user)
    ]


@router.post("/growth", response_model=GrowthRead, status_code=201)
def post_growth(
    payload: GrowthCreate,
    response: Response,
    db: Session = Depends(get_db),
    user: User = Depends(require_writer),
) -> GrowthRead:
    row, replay = create_growth(db, user, payload)
    mark_created(response, replay)
    return next(item for item in get_growth(db, user) if item.id == row.id)


@router.get("/maintenance", response_model=list[MaintenanceRead])
def get_maintenance(
    db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> list[MaintenanceRead]:
    return [
        MaintenanceRead(
            id=row.id,
            public_code=row.public_code,
            tree_id=row.tree_id,
            batch_id=row.batch_id,
            site_id=row.site_id,
            target_code=_target_code(row),
            activity_type=row.activity_type,
            performed_on=row.performed_on,
            notes=row.notes,
            data_origin=row.data_origin,
        )
        for row in list_maintenance(db, user=user)
    ]


@router.post("/maintenance", response_model=MaintenanceRead, status_code=201)
def post_maintenance(
    payload: MaintenanceCreate,
    response: Response,
    db: Session = Depends(get_db),
    user: User = Depends(require_writer),
) -> MaintenanceRead:
    row, replay = create_maintenance(db, user, payload)
    mark_created(response, replay)
    return next(item for item in get_maintenance(db, user) if item.id == row.id)


@router.get("/harvests", response_model=list[HarvestRead])
def get_harvests(
    db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> list[HarvestRead]:
    return [
        HarvestRead(
            id=row.id,
            public_code=row.public_code,
            tree_id=row.tree_id,
            batch_id=row.batch_id,
            target_code=_target_code(row),
            harvested_on=row.harvested_on,
            quantity=row.quantity,
            quantity_remaining=row.quantity_remaining,
            unit=row.unit,
            notes=row.notes,
            data_origin=row.data_origin,
        )
        for row in list_harvests(db, user=user)
    ]


@router.post("/harvests", response_model=HarvestRead, status_code=201)
def post_harvest(
    payload: HarvestCreate,
    response: Response,
    db: Session = Depends(get_db),
    user: User = Depends(require_writer),
) -> HarvestRead:
    row, replay = create_harvest(db, user, payload)
    mark_created(response, replay)
    return next(item for item in get_harvests(db, user) if item.id == row.id)


@router.get("/sales", response_model=list[SaleRead])
def get_sales(
    db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> list[SaleRead]:
    return [
        SaleRead(
            id=row.id,
            public_code=row.public_code,
            harvest_id=row.harvest_id,
            harvest_code=row.harvest.public_code if row.harvest else None,
            sold_on=row.sold_on,
            quantity=row.quantity,
            unit=row.unit,
            amount_rwf=row.amount_rwf,
            purpose=row.purpose,
            buyer_name=row.buyer_name,
            notes=row.notes,
            data_origin=row.data_origin,
        )
        for row in list_sales(db, user=user)
    ]


@router.post("/sales", response_model=SaleRead, status_code=201)
def post_sale(
    payload: SaleCreate,
    response: Response,
    db: Session = Depends(get_db),
    user: User = Depends(require_writer),
) -> SaleRead:
    row, replay = create_sale(db, user, payload)
    mark_created(response, replay)
    return next(item for item in get_sales(db, user) if item.id == row.id)


@router.get("/harvest-offers", response_model=list[HarvestOffer])
def get_harvest_offers(
    db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> list[HarvestOffer]:
    return collect_offers(db, user)


@router.get("/harvest-interests", response_model=list[HarvestInterestRead])
def get_harvest_interests(
    db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> list[HarvestInterestRead]:
    return list_interests(db, user)


@router.post("/harvest-interests", response_model=HarvestInterestRead, status_code=201)
def post_harvest_interest(
    payload: HarvestInterestCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> HarvestInterestRead:
    return create_interest(db, user, payload)


@router.patch("/harvest-interests/{interest_id}", response_model=HarvestInterestRead)
def patch_harvest_interest(
    interest_id: uuid.UUID,
    payload: HarvestInterestUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> HarvestInterestRead:
    return update_interest(db, user, interest_id, payload)


@router.get("/harvests/forecast", response_model=HarvestForecast)
def get_harvest_forecast(
    district: str | None = None,
    species_id: uuid.UUID | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> HarvestForecast:
    return collect_forecast(db, user, district=district, species_id=species_id)


@router.get("/harvests/overview", response_model=HarvestOverview)
def get_harvest_overview(
    db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> HarvestOverview:
    return harvest_overview(db, user=user)


@router.get("/harvest-feedback", response_model=list[HarvestFeedbackRead])
def get_harvest_feedback(
    db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> list[HarvestFeedbackRead]:
    return list_feedback(db, user=user)


@router.post("/harvest-feedback", response_model=HarvestFeedbackRead, status_code=201)
def post_harvest_feedback(
    payload: HarvestFeedbackCreate,
    response: Response,
    db: Session = Depends(get_db),
    user: User = Depends(require_writer),
) -> HarvestFeedbackRead:
    row, replay = create_feedback(db, user, payload)
    mark_created(response, replay)
    return next(item for item in list_feedback(db, user=user) if item.id == row.id)


@router.get("/harvest-notices", response_model=list[HarvestNoticeRead])
def get_harvest_notices(
    db: Session = Depends(get_db), user: User = Depends(require_attention)
) -> list[HarvestNoticeRead]:
    return list_notices(db, user=user)


@router.get("/advisories", response_model=list[AdvisoryRead])
def get_advisories(
    db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> list[AdvisoryRead]:
    return [
        AdvisoryRead(
            id=row.id,
            public_code=row.public_code,
            title=row.title,
            body=row.body,
            species_id=row.species_id,
            species_common_name=row.species.common_name if row.species else None,
            farmer_id=row.farmer_id,
            farmer_name=row.farmer.display_name if row.farmer else None,
            site_id=row.site_id,
            site_name=row.site.name if row.site else None,
            issued_on=row.issued_on,
            data_origin=row.data_origin,
        )
        for row in list_advisories(db, user=user)
    ]


@router.post("/advisories", response_model=AdvisoryRead, status_code=201)
def post_advisory(
    payload: AdvisoryCreate,
    response: Response,
    db: Session = Depends(get_db),
    user: User = Depends(require_writer),
) -> AdvisoryRead:
    row, replay = create_advisory(db, user, payload)
    mark_created(response, replay)
    return next(item for item in get_advisories(db, user) if item.id == row.id)


@router.get("/overview/mine", response_model=FarmerOverview)
def my_overview(
    db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> FarmerOverview:
    return collect_farmer_overview(db, user)


@router.get("/overview/officer", response_model=OfficerOverview)
def officer_overview(
    db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> OfficerOverview:
    return collect_officer_overview(db, user)


@router.get("/overview/country", response_model=CountryOverview)
def country_overview(
    db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> CountryOverview:
    if user.role != "viewer":
        raise DomainError("This overview is for a viewer account.", status_code=403)
    return collect_country_overview(db)


@router.get("/analytics", response_model=AnalyticsResponse)
def analytics(
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> AnalyticsResponse:
    return collect_analytics(db, user, start_date=start_date, end_date=end_date)


@router.get("/agents/board", response_model=AgentBoardResponse)
def agent_board(
    district: str | None = Query(default=None, max_length=120),
    species_id: uuid.UUID | None = Query(default=None),
    db: Session = Depends(get_db),
    user: User = Depends(require_admin),
) -> AgentBoardResponse:
    return collect_agent_board(db, user, district=district, species_id=species_id)


@router.get("/dashboard", response_model=DashboardResponse)
def dashboard(
    district: str | None = Query(default=None),
    species_id: uuid.UUID | None = Query(default=None),
    range: str = Query(default="90"),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> DashboardResponse:
    return collect_dashboard(
        db,
        user,
        district=district,
        species_id=species_id,
        range_name=range,
        start_date=start_date,
        end_date=end_date,
    )


def _authenticate_stream_user(token: str | None) -> uuid.UUID:
    if not token:
        raise HTTPException(
            status_code=401,
            detail="Authentication is required.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        payload = decode_access_token(token)
        user_id = uuid.UUID(str(payload.get("sub")))
    except (jwt.PyJWTError, ValueError, TypeError) as exc:
        raise HTTPException(
            status_code=401,
            detail="Authentication is required.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    with SessionLocal() as db:
        user = db.get(User, user_id)
        if user is None or not user.is_active:
            raise HTTPException(
                status_code=401,
                detail="Authentication is required.",
                headers={"WWW-Authenticate": "Bearer"},
            )
    return user_id


@router.get("/dashboard/stream")
async def dashboard_stream(
    request: Request,
    district: str | None = Query(default=None),
    species_id: uuid.UUID | None = Query(default=None),
    once: bool = Query(default=False),
    token: str | None = Depends(oauth2_scheme),
) -> StreamingResponse:
    from app.services.live_stream import stream_dashboard_events

    user_id = _authenticate_stream_user(token)
    return StreamingResponse(
        stream_dashboard_events(
            user_id=user_id,
            district=district,
            species_id=species_id,
            is_disconnected=request.is_disconnected,
            once=once,
        ),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/dashboard/map", response_model=MapResponse)
def dashboard_map(
    district: str | None = Query(default=None),
    species_id: uuid.UUID | None = Query(default=None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> MapResponse:
    farmer_id = None
    entered_by = None
    forest_registered_by = None
    if user.role == "field_officer":
        entered_by = user.id
    elif user.role == "farmer":
        forest_registered_by = user.id
        farmer_id = db.scalar(select(Farmer.id).where(Farmer.user_id == user.id))
        if farmer_id is None:
            return MapResponse(features=[], unlocated=[], truncated=False)
    result = build_map(
        db,
        kind=None,
        species_id=species_id,
        category=None,
        status=None,
        query=None,
        district=district,
        farmer_id=farmer_id,
        entered_by=entered_by,
        forest_registered_by=forest_registered_by,
    )
    if user.role == "viewer":
        # Public dashboard cards expose species and geography, never household labels.
        # A forest name is a stand name, so it stays.
        for feature in result.features:
            if feature.properties.kind == "forest":
                continue
            feature.properties.title = feature.properties.species_common_name or "Planting site"
            feature.properties.subtitle = district or "Rwanda"
        for record in result.unlocated:
            record.title = "Record without coordinates"
    return result


@router.post("/assistant", response_model=AssistantReply)
def ask_assistant(
    payload: AssistantRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> AssistantReply:
    messages = [(item.role, item.content) for item in payload.messages]
    if not any(role == "user" for role, _ in messages):
        raise DomainError("Write a message first.")
    return AssistantReply(reply=assistant_reply(db, user, messages))


@router.get("/audit", response_model=Page[AuditRead])
def get_audit(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> Page[AuditRead]:
    rows, total = list_audit(db, page=page, page_size=page_size)
    return Page(
        items=[audit_to_read(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )
