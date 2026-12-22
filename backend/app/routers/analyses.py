"""Analyses : création (import + comparaison), consultation, historique, notes,
demande de vérification experte."""
from __future__ import annotations

from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from sqlalchemy import func
from sqlalchemy.orm import Session

from .. import storage
from ..ai.service import analyze_images, model_version
from ..audit import log_action
from ..db import get_db
from ..deps import get_analysis_for_user, get_current_user
from ..models import (
    Analysis,
    AnalysisImage,
    AnalysisNote,
    AnalysisStatus,
    Decision,
    SampleType,
    Species,
    User,
)
from ..schemas import AnalysisOut, ExpertRequestIn, NoteIn, Page
from ..serializers import analysis_out, analysis_summary
from ..settings_store import get_setting

router = APIRouter(prefix="/api/analyses", tags=["Analyses"])


def _clean(v: str | None, max_len: int) -> str | None:
    if v is None:
        return None
    v = v.strip()
    if not v:
        return None
    if len(v) > max_len:
        raise HTTPException(422, f"Champ trop long (max. {max_len} caractères).")
    return v


@router.post("", response_model=AnalysisOut, status_code=201)
async def create_analysis(
    request: Request,
    species_code: str = Form(..., description="Espèce animale (obligatoire)"),
    sample_type_code: str = Form(..., description="Type de prélèvement (obligatoire)"),
    files: list[UploadFile] = File(..., description="Images microscopiques (obligatoire)"),
    technique: str | None = Form(None),
    animal_age: str | None = Form(None),
    animal_breed: str | None = Form(None),
    origin: str | None = Form(None),
    case_reference: str | None = Form(None),
    sample_date: str | None = Form(None),
    remarks: str | None = Form(None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    errors: dict[str, str] = {}
    sp = db.get(Species, species_code)
    if sp is None or not sp.active:
        errors["species_code"] = "Veuillez choisir une espèce animale valide."
    st = db.get(SampleType, sample_type_code)
    if st is None or not st.active:
        errors["sample_type_code"] = "Veuillez choisir un type de prélèvement valide."
    files = [f for f in files if f.filename]
    max_n = int(get_setting(db, "max_images_per_analysis"))
    if not files:
        errors["files"] = "Au moins une image microscopique est obligatoire."
    elif len(files) > max_n:
        errors["files"] = f"Maximum {max_n} images par analyse."
    parsed_date: date | None = None
    if sample_date:
        try:
            parsed_date = date.fromisoformat(sample_date)
            if parsed_date > date.today():
                errors["sample_date"] = "La date du prélèvement ne peut pas être dans le futur."
        except ValueError:
            errors["sample_date"] = "Date invalide (format attendu AAAA-MM-JJ)."
    if errors:
        raise HTTPException(422, {"message": "Certains champs sont invalides.", "fields": errors})

    stored = []
    try:
        for f in files:
            data = await f.read()
            try:
                stored.append((f.filename, storage.ingest_image(
                    data, f.filename, f"analyses/{user.id}",
                    max_bytes=int(get_setting(db, "max_file_mb")) * 1_000_000,
                    min_side=int(get_setting(db, "min_image_side_px")),
                )))
            except storage.ImageRejected as e:
                raise HTTPException(422, {"message": f"« {f.filename} » : {e}", "fields": {"files": str(e)}})
    except HTTPException:
        for _, s in stored:
            storage.delete(s.storage_key)
            storage.delete(s.original_key)
        raise

    result, per_image = analyze_images(db, [s.display_image for _, s in stored], species_code, sample_type_code)

    a = Analysis(
        owner_id=user.id, species_code=species_code, sample_type_code=sample_type_code,
        technique=_clean(technique, 150), animal_age=_clean(animal_age, 50),
        animal_breed=_clean(animal_breed, 100), origin=_clean(origin, 200),
        case_reference=_clean(case_reference, 100), sample_date=parsed_date,
        remarks=_clean(remarks, 5000), status=AnalysisStatus.completed, saved=False,
        decision=Decision(result["decision"]), result=result, model_version=model_version(),
    )
    for pos, ((fname, s), pi) in enumerate(zip(stored, per_image)):
        a.images.append(AnalysisImage(
            position=pos, storage_key=s.storage_key, original_key=s.original_key,
            original_filename=(fname or "")[:255], sha256=s.sha256, width=s.width, height=s.height,
            quality=pi["quality"], result={"top": pi["top"]}, embedding=pi["embedding"],
        ))
    db.add(a)
    db.commit()
    log_action(db, "analysis.create", user, "analysis", a.id,
               {"images": len(stored), "decision": result["decision"]}, request)
    return analysis_out(a, user)


@router.get("", response_model=Page)
def my_history(
    page: int = 1,
    page_size: int = 20,
    species: str | None = None,
    sample_type: str | None = None,
    status: str | None = None,
    q: str | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Historique : UNIQUEMENT les analyses de l'utilisateur connecté."""
    query = db.query(Analysis).filter(Analysis.owner_id == user.id, Analysis.saved.is_(True))
    if species:
        query = query.filter(Analysis.species_code == species)
    if sample_type:
        query = query.filter(Analysis.sample_type_code == sample_type)
    if status:
        query = query.filter(Analysis.status == status)
    if q:
        query = query.filter(Analysis.case_reference.ilike(f"%{q}%"))
    total = query.count()
    page_size = max(1, min(page_size, 100))
    rows = query.order_by(Analysis.created_at.desc()).offset((max(page, 1) - 1) * page_size).limit(page_size).all()
    return Page(items=[analysis_summary(a) for a in rows], total=total, page=page, page_size=page_size)


@router.get("/stats")
def my_stats(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    base = db.query(Analysis).filter(Analysis.owner_id == user.id, Analysis.saved.is_(True))
    by_status = dict(
        db.query(Analysis.status, func.count()).filter(Analysis.owner_id == user.id, Analysis.saved.is_(True))
        .group_by(Analysis.status).all()
    )
    by_decision = dict(
        db.query(Analysis.decision, func.count()).filter(Analysis.owner_id == user.id, Analysis.saved.is_(True))
        .group_by(Analysis.decision).all()
    )
    recent = base.order_by(Analysis.created_at.desc()).limit(5).all()
    return {
        "total_saved": base.count(),
        "pending_expert": by_status.get(AnalysisStatus.pending_expert, 0),
        "expert_verified": by_status.get(AnalysisStatus.expert_verified, 0),
        "uncertain": sum(v for k, v in by_decision.items() if k and k != Decision.match),
        "recent": [analysis_summary(a) for a in recent],
    }


@router.get("/{analysis_id}", response_model=AnalysisOut)
def get_analysis(analysis_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return analysis_out(get_analysis_for_user(analysis_id, user, db), user)


def _own(analysis_id: int, user: User, db: Session) -> Analysis:
    a = db.get(Analysis, analysis_id)
    if a is None or a.owner_id != user.id:
        raise HTTPException(404, "Analyse introuvable.")
    return a


@router.post("/{analysis_id}/save", response_model=AnalysisOut)
def save_analysis(analysis_id: int, request: Request, db: Session = Depends(get_db),
                  user: User = Depends(get_current_user)):
    a = _own(analysis_id, user, db)
    a.saved = True
    db.commit()
    log_action(db, "analysis.save", user, "analysis", a.id, request=request)
    return analysis_out(a, user)


@router.post("/{analysis_id}/notes", response_model=AnalysisOut)
def add_note(analysis_id: int, data: NoteIn, request: Request, db: Session = Depends(get_db),
             user: User = Depends(get_current_user)):
    a = get_analysis_for_user(analysis_id, user, db)
    a.notes.append(AnalysisNote(author_id=user.id, text=data.text.strip()))
    db.commit()
    db.refresh(a)
    log_action(db, "analysis.note", user, "analysis", a.id, request=request)
    return analysis_out(a, user)


@router.post("/{analysis_id}/request-review", response_model=AnalysisOut)
def request_review(analysis_id: int, data: ExpertRequestIn, request: Request, db: Session = Depends(get_db),
                   user: User = Depends(get_current_user)):
    if not get_setting(db, "expert_review_enabled"):
        raise HTTPException(403, "La vérification par un expert n'est pas activée.")
    a = _own(analysis_id, user, db)
    if a.status == AnalysisStatus.pending_expert:
        raise HTTPException(409, "Une vérification est déjà en cours pour cette analyse.")
    a.saved = True  # une analyse soumise est automatiquement enregistrée
    a.status = AnalysisStatus.pending_expert
    a.expert_requested_at = datetime.now(timezone.utc)
    a.expert_request_message = (data.message or "").strip() or None
    db.commit()
    log_action(db, "analysis.request_review", user, "analysis", a.id, request=request)
    return analysis_out(a, user)


@router.delete("/{analysis_id}", status_code=204)
def delete_analysis(analysis_id: int, request: Request, db: Session = Depends(get_db),
                    user: User = Depends(get_current_user)):
    a = _own(analysis_id, user, db)
    keys = [(i.storage_key, i.original_key) for i in a.images]
    db.delete(a)
    db.commit()
    for k1, k2 in keys:
        storage.delete(k1)
        storage.delete(k2)
    log_action(db, "analysis.delete", user, "analysis", analysis_id, request=request)
