"""Accès contrôlé aux fichiers image.

Double contrôle : l'utilisateur doit être authentifié ET présenter une signature
temporaire valide pour ce fichier précis. Les droits d'accès sont revérifiés
côté serveur (propriétaire de l'analyse, rôle, statut de la fiche).
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.orm import Session

from .. import storage
from ..db import get_db
from ..deps import can_edit_library, can_view_analysis, get_current_user
from ..models import AnalysisImage, ReferenceImage, SheetStatus, User
from ..security import verify_file_signature

router = APIRouter(prefix="/api/files", tags=["Fichiers"])

_HEADERS = {"Cache-Control": "private, max-age=300", "X-Content-Type-Options": "nosniff"}


@router.get("/reference/{image_id}")
def reference_file(image_id: int, sig: str, db: Session = Depends(get_db),
                   user: User = Depends(get_current_user)):
    if not verify_file_signature("reference", image_id, sig):
        raise HTTPException(403, "Lien d'accès invalide ou expiré.")
    img = db.get(ReferenceImage, image_id)
    if img is None:
        raise HTTPException(404, "Image introuvable.")
    if img.organism.status != SheetStatus.validated and not can_edit_library(user):
        raise HTTPException(404, "Image introuvable.")
    return Response(storage.read_bytes(img.storage_key), media_type=storage.media_type_for(img.storage_key),
                    headers=_HEADERS)


@router.get("/analysis/{image_id}")
def analysis_file(image_id: int, sig: str, db: Session = Depends(get_db),
                  user: User = Depends(get_current_user)):
    if not verify_file_signature("analysis", image_id, sig):
        raise HTTPException(403, "Lien d'accès invalide ou expiré.")
    img = db.get(AnalysisImage, image_id)
    if img is None or not can_view_analysis(user, img.analysis):
        raise HTTPException(404, "Image introuvable.")
    return Response(storage.read_bytes(img.storage_key), media_type=storage.media_type_for(img.storage_key),
                    headers=_HEADERS)
