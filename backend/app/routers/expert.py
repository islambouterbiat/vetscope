"""Espace expert : file des analyses à vérifier et décisions."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from .. import storage
from ..ai.service import compute_reference_embedding, index_manager
from ..audit import log_action
from ..db import get_db
from ..deps import require_expert
from ..models import (
    Analysis,
    AnalysisStatus,
    ExpertReview,
    Organism,
    ReferenceImage,
    ReviewDecision,
    User,
)
from ..schemas import AnalysisOut, Page, ReviewIn
from ..serializers import analysis_out, analysis_summary

router = APIRouter(prefix="/api/expert", tags=["Expert"])


@router.get("/queue", response_model=Page)
def queue(status: str = "pending", page: int = 1, page_size: int = 30,
          db: Session = Depends(get_db), _: User = Depends(require_expert)):
    q = db.query(Analysis).filter(Analysis.expert_requested_at.isnot(None))
    if status == "pending":
        q = q.filter(Analysis.status == AnalysisStatus.pending_expert)
    elif status == "done":
        q = q.filter(Analysis.status.in_([AnalysisStatus.expert_verified, AnalysisStatus.expert_inconclusive]))
    total = q.count()
    rows = q.order_by(Analysis.expert_requested_at.asc()).offset((page - 1) * page_size).limit(page_size).all()
    return Page(items=[analysis_summary(a, include_owner=True) for a in rows], total=total, page=page,
                page_size=page_size)


@router.get("/reviews")
def review_history(limit: int = 100, db: Session = Depends(get_db), _: User = Depends(require_expert)):
    rows = db.query(ExpertReview).order_by(ExpertReview.created_at.desc()).limit(min(limit, 500)).all()
    return [
        {
            "id": r.id, "analysis_id": r.analysis_id, "decision": r.decision.value,
            "organism_name": r.organism.scientific_name if r.organism else None,
            "ai_top_candidate": ((r.analysis.result or {}).get("candidates") or [{}])[0].get("scientific_name"),
            "justification": r.justification, "expert_name": r.expert.full_name,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]


@router.post("/analyses/{analysis_id}/review", response_model=AnalysisOut)
def review(analysis_id: int, data: ReviewIn, request: Request, db: Session = Depends(get_db),
           expert: User = Depends(require_expert)):
    a = db.get(Analysis, analysis_id)
    if a is None or a.expert_requested_at is None:
        raise HTTPException(404, "Analyse introuvable dans la file de vérification.")
    org = None
    if data.decision in (ReviewDecision.confirmed, ReviewDecision.corrected):
        if data.organism_id is None:
            raise HTTPException(422, "Indiquez l'organisme confirmé ou corrigé.")
        org = db.get(Organism, data.organism_id)
        if org is None:
            raise HTTPException(422, "Organisme inconnu.")
    a.reviews.append(ExpertReview(
        expert_id=expert.id, decision=data.decision, organism_id=org.id if org else None,
        justification=data.justification.strip(), remarks=(data.remarks or "").strip() or None,
    ))
    a.status = (AnalysisStatus.expert_verified if org else AnalysisStatus.expert_inconclusive)

    added = []
    if data.add_to_library and org is not None:
        # Amélioration continue : l'image vérifiée est proposée comme référence. Elle est
        # copiée dans la bibliothèque ; la fiche passe « en attente de vérification »
        # si elle n'est pas déjà validée (un validateur devra la relire).
        for img in a.images:
            if img.quality and img.quality.get("level") == "insufficient":
                continue
            raw = storage.read_bytes(img.storage_key)
            key = f"library/{org.id}/from_analysis_{a.id}_{img.id}{'.png' if img.storage_key.endswith('.png') else '.jpg'}"
            storage.write_bytes(key, raw)
            ref = ReferenceImage(
                organism_id=org.id, storage_key=key, original_key=None, sha256=img.sha256,
                width=img.width, height=img.height,
                caption=f"Cas vérifié par expert (analyse n° {a.id})",
                species_code=a.species_code, sample_type_code=a.sample_type_code, technique=a.technique,
                source=f"Analyse VETSCOPE n° {a.id}, vérifiée par {expert.full_name}",
                license="Contribution utilisateur — usage interne VETSCOPE (à confirmer)",
                source_group=f"analysis-{a.id}", from_analysis_id=a.id, created_by_id=expert.id,
                is_active=False,  # inactive tant qu'un validateur ne l'a pas activée
            )
            compute_reference_embedding(db, ref, storage.load_image(key))
            db.add(ref)
            added.append(img.id)
        index_manager.invalidate()
    db.commit()
    db.refresh(a)
    log_action(db, "expert.review", expert, "analysis", a.id,
               {"decision": data.decision.value, "organism_id": data.organism_id,
                "ai_top": ((a.result or {}).get("candidates") or [{}])[0].get("organism_id"),
                "images_proposed_to_library": added}, request)
    return analysis_out(a, expert)
