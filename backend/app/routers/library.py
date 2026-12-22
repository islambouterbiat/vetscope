"""Bibliothèque / Atlas microscopique privé."""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from sqlalchemy import or_
from sqlalchemy.orm import Session

from .. import storage
from ..ai.service import compute_reference_embedding, index_manager
from ..audit import log_action
from ..db import get_db
from ..deps import can_edit_library, can_validate_library, get_current_user, require_admin, require_library_editor
from ..models import (
    Organism,
    OrganismCategory,
    ReferenceImage,
    SampleType,
    SheetStatus,
    Species,
    User,
)
from ..schemas import OrganismIn, OrganismOut, ReferenceImageOut, SampleTypeOut, SpeciesOut, StatusChangeIn
from ..serializers import organism_out, reference_image_out
from ..settings_store import get_setting

router = APIRouter(prefix="/api", tags=["Bibliothèque"])

ALLOWED_TRANSITIONS = {
    SheetStatus.draft: {SheetStatus.pending_review, SheetStatus.archived},
    SheetStatus.pending_review: {SheetStatus.validated, SheetStatus.draft, SheetStatus.archived},
    SheetStatus.validated: {SheetStatus.archived, SheetStatus.pending_review},
    SheetStatus.archived: {SheetStatus.draft},
}


@router.get("/reference/species", response_model=list[SpeciesOut])
def list_species(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    return db.query(Species).order_by(Species.sort_order).all()


@router.get("/reference/sample-types", response_model=list[SampleTypeOut])
def list_sample_types(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    return db.query(SampleType).order_by(SampleType.sort_order).all()


def _get_visible(db: Session, organism_id: int, user: User) -> Organism:
    o = db.get(Organism, organism_id)
    if o is None or (o.status != SheetStatus.validated and not can_edit_library(user)):
        raise HTTPException(404, "Fiche introuvable.")
    return o


@router.get("/library/organisms", response_model=list[OrganismOut])
def list_organisms(
    q: str | None = None,
    category: OrganismCategory | None = None,
    species: str | None = None,
    sample_type: str | None = None,
    technique: str | None = None,
    status: SheetStatus | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    query = db.query(Organism)
    if not can_edit_library(user):
        query = query.filter(Organism.status == SheetStatus.validated)
    elif status:
        query = query.filter(Organism.status == status)
    if q:
        like = f"%{q.strip()}%"
        query = query.filter(or_(Organism.scientific_name.ilike(like), Organism.common_name.ilike(like),
                                 Organism.group_name.ilike(like)))
    if category:
        query = query.filter(Organism.category == category)
    if species:
        query = query.filter(Organism.species.any(Species.code == species))
    if sample_type:
        query = query.filter(Organism.sample_types.any(SampleType.code == sample_type))
    if technique:
        like = f"%{technique.strip()}%"
        query = query.filter(or_(Organism.preparation_techniques.ilike(like), Organism.staining.ilike(like)))
    return [organism_out(o, with_images=False) for o in query.order_by(Organism.scientific_name).all()]


@router.get("/library/organisms/{organism_id}", response_model=OrganismOut)
def get_organism(organism_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return organism_out(_get_visible(db, organism_id, user), include_inactive=can_edit_library(user))


def _apply(db: Session, o: Organism, data: OrganismIn) -> None:
    payload = data.model_dump(exclude={"species", "sample_types"})
    for k, v in payload.items():
        setattr(o, k, v)
    o.morphology_features = [f.strip() for f in data.morphology_features if f.strip()]
    o.species = db.query(Species).filter(Species.code.in_(data.species)).all()
    o.sample_types = db.query(SampleType).filter(SampleType.code.in_(data.sample_types)).all()
    if len(o.species) != len(set(data.species)) or len(o.sample_types) != len(set(data.sample_types)):
        raise HTTPException(422, "Espèce ou type de prélèvement inconnu.")


@router.post("/library/organisms", response_model=OrganismOut, status_code=201)
def create_organism(data: OrganismIn, request: Request, db: Session = Depends(get_db),
                    user: User = Depends(require_library_editor)):
    o = Organism(status=SheetStatus.draft, created_by_id=user.id, category=data.category,
                 scientific_name=data.scientific_name)
    _apply(db, o, data)
    db.add(o)
    db.commit()
    log_action(db, "library.create", user, "organism", o.id, {"name": o.scientific_name}, request)
    return organism_out(o)


@router.put("/library/organisms/{organism_id}", response_model=OrganismOut)
def update_organism(organism_id: int, data: OrganismIn, request: Request, db: Session = Depends(get_db),
                    user: User = Depends(require_library_editor)):
    o = db.get(Organism, organism_id)
    if o is None:
        raise HTTPException(404, "Fiche introuvable.")
    before = {"name": o.scientific_name, "status": o.status.value}
    _apply(db, o, data)
    db.commit()
    index_manager.invalidate()
    log_action(db, "library.update", user, "organism", o.id, {"before": before}, request)
    return organism_out(o, include_inactive=True)


@router.post("/library/organisms/{organism_id}/status", response_model=OrganismOut)
def change_status(organism_id: int, data: StatusChangeIn, request: Request, db: Session = Depends(get_db),
                  user: User = Depends(require_library_editor)):
    o = db.get(Organism, organism_id)
    if o is None:
        raise HTTPException(404, "Fiche introuvable.")
    if data.status not in ALLOWED_TRANSITIONS[o.status]:
        raise HTTPException(409, f"Transition non autorisée : {o.status.value} → {data.status.value}.")
    if data.status == SheetStatus.validated:
        if not can_validate_library(user):
            raise HTTPException(403, "Vous n'avez pas la permission de valider les fiches.")
        if not o.sample_types:
            raise HTTPException(422, "Une fiche validée doit indiquer au moins un type de prélèvement.")
        if not [i for i in o.images if i.is_active]:
            raise HTTPException(422, "Une fiche validée doit contenir au moins une image de référence.")
        o.validated_at = datetime.now(timezone.utc)
        o.validated_by_id = user.id
    old = o.status
    o.status = data.status
    db.commit()
    index_manager.invalidate()
    log_action(db, "library.status_change", user, "organism", o.id,
               {"from": old.value, "to": data.status.value, "comment": data.comment}, request)
    return organism_out(o)


@router.delete("/library/organisms/{organism_id}", status_code=204)
def delete_organism(organism_id: int, request: Request, db: Session = Depends(get_db),
                    user: User = Depends(require_admin)):
    o = db.get(Organism, organism_id)
    if o is None:
        raise HTTPException(404, "Fiche introuvable.")
    if o.status not in (SheetStatus.draft, SheetStatus.archived):
        raise HTTPException(409, "Archivez d'abord la fiche avant de la supprimer.")
    keys = [(i.storage_key, i.original_key) for i in o.images]
    name = o.scientific_name
    db.delete(o)
    db.commit()
    for k1, k2 in keys:
        storage.delete(k1)
        storage.delete(k2)
    index_manager.invalidate()
    log_action(db, "library.delete", user, "organism", organism_id, {"name": name}, request)


@router.post("/library/organisms/{organism_id}/images", response_model=ReferenceImageOut, status_code=201)
async def upload_reference_image(
    organism_id: int,
    request: Request,
    file: UploadFile = File(...),
    source: str = Form(..., min_length=2, description="Provenance de l'image"),
    license: str = Form(..., min_length=2, description="Droits d'utilisation"),
    credit: str | None = Form(None),
    caption: str | None = Form(None),
    species_code: str | None = Form(None),
    sample_type_code: str | None = Form(None),
    technique: str | None = Form(None),
    stain: str | None = Form(None),
    magnification: str | None = Form(None),
    microscope: str | None = Form(None),
    source_group: str | None = Form(None),
    db: Session = Depends(get_db),
    user: User = Depends(require_library_editor),
):
    o = db.get(Organism, organism_id)
    if o is None:
        raise HTTPException(404, "Fiche introuvable.")
    data = await file.read()
    try:
        stored = storage.ingest_image(
            data, file.filename, f"library/{organism_id}",
            max_bytes=int(get_setting(db, "max_file_mb")) * 1_000_000,
            min_side=int(get_setting(db, "min_image_side_px")),
        )
    except storage.ImageRejected as e:
        raise HTTPException(422, str(e))
    if db.query(ReferenceImage).filter(ReferenceImage.sha256 == stored.sha256,
                                       ReferenceImage.organism_id == organism_id).first():
        storage.delete(stored.storage_key)
        storage.delete(stored.original_key)
        raise HTTPException(409, "Cette image est déjà présente dans la fiche.")
    ref = ReferenceImage(
        organism_id=o.id, storage_key=stored.storage_key, original_key=stored.original_key,
        sha256=stored.sha256, width=stored.width, height=stored.height, caption=caption,
        species_code=species_code or None, sample_type_code=sample_type_code or None,
        technique=technique, stain=stain, magnification=magnification, microscope=microscope,
        source=source, license=license, credit=credit, source_group=source_group,
        created_by_id=user.id,
    )
    compute_reference_embedding(db, ref, stored.display_image)
    db.add(ref)
    db.commit()
    index_manager.invalidate()
    log_action(db, "library.image_add", user, "reference_image", ref.id,
               {"organism_id": o.id, "source": source, "license": license}, request)
    return reference_image_out(ref)


@router.patch("/library/images/{image_id}", response_model=ReferenceImageOut)
def update_reference_image(image_id: int, payload: dict, request: Request, db: Session = Depends(get_db),
                           user: User = Depends(require_library_editor)):
    ref = db.get(ReferenceImage, image_id)
    if ref is None:
        raise HTTPException(404, "Image introuvable.")
    editable = {"caption", "technique", "stain", "magnification", "microscope", "source", "license",
                "credit", "source_group", "is_active", "species_code", "sample_type_code"}
    for k, v in payload.items():
        if k not in editable:
            raise HTTPException(422, f"Champ non modifiable : {k}")
        if k in ("source", "license") and (not v or len(str(v).strip()) < 2):
            raise HTTPException(422, "La provenance et les droits d'utilisation sont obligatoires.")
        setattr(ref, k, v)
    db.commit()
    index_manager.invalidate()
    log_action(db, "library.image_update", user, "reference_image", ref.id, payload, request)
    return reference_image_out(ref)


@router.delete("/library/images/{image_id}", status_code=204)
def delete_reference_image(image_id: int, request: Request, db: Session = Depends(get_db),
                           user: User = Depends(require_library_editor)):
    ref = db.get(ReferenceImage, image_id)
    if ref is None:
        raise HTTPException(404, "Image introuvable.")
    keys = (ref.storage_key, ref.original_key)
    org_id = ref.organism_id
    db.delete(ref)
    db.commit()
    storage.delete(keys[0])
    storage.delete(keys[1])
    index_manager.invalidate()
    log_action(db, "library.image_delete", user, "reference_image", image_id, {"organism_id": org_id}, request)
