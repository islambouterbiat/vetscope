"""Espace administration : comptes, rôles, journaux, paramètres, supervision."""
from __future__ import annotations

import json
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from .. import storage
from ..ai.service import embedder, index_manager, model_version, reindex_all
from ..audit import log_action
from ..config import get_settings
from ..db import get_db
from ..deps import require_admin
from ..maintenance import purge_expired
from ..models import (
    Analysis,
    AnalysisStatus,
    AuditLog,
    Organism,
    ReferenceImage,
    Role,
    SheetStatus,
    User,
)
from ..schemas import AuditOut, Page, SettingsIn, UserAdminUpdate, UserOut
from ..serializers import analysis_summary
from ..settings_store import DEFAULTS, all_settings, set_setting

router = APIRouter(prefix="/api/admin", tags=["Administration"])


@router.get("/users", response_model=list[UserOut])
def list_users(q: str | None = None, role: Role | None = None, db: Session = Depends(get_db),
               _: User = Depends(require_admin)):
    query = db.query(User)
    if q:
        query = query.filter(or_(User.email.ilike(f"%{q}%"), User.full_name.ilike(f"%{q}%")))
    if role:
        query = query.filter(User.role == role)
    return query.order_by(User.created_at.desc()).all()


@router.patch("/users/{user_id}", response_model=UserOut)
def update_user(user_id: int, data: UserAdminUpdate, request: Request, db: Session = Depends(get_db),
                admin: User = Depends(require_admin)):
    u = db.get(User, user_id)
    if u is None:
        raise HTTPException(404, "Utilisateur introuvable.")
    changes = data.model_dump(exclude_unset=True)
    if u.id == admin.id and (changes.get("role") not in (None, Role.admin) or changes.get("is_active") is False):
        raise HTTPException(409, "Vous ne pouvez pas retirer vos propres droits d'administrateur.")
    before = {"role": u.role.value, "is_active": u.is_active, "can_validate_library": u.can_validate_library}
    for k, v in changes.items():
        setattr(u, k, v)
    if "role" in changes or changes.get("is_active") is False:
        u.token_version += 1  # force une reconnexion avec les nouveaux droits
    db.commit()
    action = "admin.role_change" if "role" in changes and before["role"] != u.role.value else "admin.user_update"
    log_action(db, action, admin, "user", u.id,
               {"target": u.email, "before": before, "changes": {k: str(v) for k, v in changes.items()}}, request)
    return u


@router.get("/audit", response_model=Page)
def audit_logs(page: int = 1, page_size: int = 50, action: str | None = None, user_email: str | None = None,
               db: Session = Depends(get_db), _: User = Depends(require_admin)):
    q = db.query(AuditLog)
    if action:
        q = q.filter(AuditLog.action.ilike(f"{action}%"))
    if user_email:
        q = q.filter(AuditLog.user_email.ilike(f"%{user_email}%"))
    total = q.count()
    page_size = max(1, min(page_size, 200))
    rows = q.order_by(AuditLog.id.desc()).offset((page - 1) * page_size).limit(page_size).all()
    return Page(items=[AuditOut.model_validate(r) for r in rows], total=total, page=page, page_size=page_size)


@router.get("/settings")
def get_app_settings(db: Session = Depends(get_db), _: User = Depends(require_admin)):
    return all_settings(db)


@router.put("/settings")
def put_app_settings(data: SettingsIn, request: Request, db: Session = Depends(get_db),
                     admin: User = Depends(require_admin)):
    for k, v in data.values.items():
        if k not in DEFAULTS:
            raise HTTPException(422, f"Paramètre inconnu : {k}")
        if type(DEFAULTS[k]) is bool and not isinstance(v, bool):
            raise HTTPException(422, f"Valeur booléenne attendue pour {k}")
        if type(DEFAULTS[k]) is int and (not isinstance(v, int) or isinstance(v, bool) or v < 0):
            raise HTTPException(422, f"Entier positif attendu pour {k}")
        set_setting(db, k, v)
    db.commit()
    index_manager.invalidate()
    log_action(db, "admin.settings_change", admin, "settings", None, data.values, request)
    return all_settings(db)


@router.get("/analyses", response_model=Page)
def all_analyses(page: int = 1, page_size: int = 30, db: Session = Depends(get_db),
                 admin: User = Depends(require_admin)):
    q = db.query(Analysis).filter(Analysis.saved.is_(True))
    total = q.count()
    rows = q.order_by(Analysis.created_at.desc()).offset((page - 1) * page_size).limit(page_size).all()
    return Page(items=[analysis_summary(a, include_owner=True) for a in rows], total=total, page=page,
                page_size=page_size)


@router.get("/overview")
def overview(db: Session = Depends(get_db), _: User = Depends(require_admin)):
    s = get_settings()
    calib = index_manager.calibration()
    report_path = s.model_dir / "evaluation_report.json"
    report = json.loads(report_path.read_text(encoding="utf-8")) if report_path.exists() else None
    storage_bytes = sum(p.stat().st_size for p in s.storage_dir.rglob("*") if p.is_file())
    return {
        "users": {k.value: v for k, v in db.query(User.role, func.count()).group_by(User.role).all()},
        "organisms": {k.value: v for k, v in db.query(Organism.status, func.count()).group_by(Organism.status).all()},
        "reference_images": db.query(ReferenceImage).count(),
        "reference_images_inactive": db.query(ReferenceImage).filter(ReferenceImage.is_active.is_(False)).count(),
        "analyses_saved": db.query(Analysis).filter(Analysis.saved.is_(True)).count(),
        "analyses_pending_expert": db.query(Analysis).filter(Analysis.status == AnalysisStatus.pending_expert).count(),
        "index_size": len(index_manager.get(db)),
        "validated_organisms": db.query(Organism).filter(Organism.status == SheetStatus.validated).count(),
        "embedder": embedder().version,
        "model_version": model_version(),
        "calibrated": calib is not None,
        "calibration": calib.__dict__ if calib else None,
        "evaluation_report": report,
        "storage_mb": round(storage_bytes / 1e6, 1),
        "storage_encrypted": bool(s.storage_encryption_key),
        "environment": s.env,
        "server_time": datetime.now().isoformat(),
    }


@router.post("/reindex")
def reindex(request: Request, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    n = reindex_all(db, storage.load_image)
    log_action(db, "admin.reindex", admin, "model", None, {"images": n}, request)
    return {"reindexed": n}


@router.post("/purge")
def purge(request: Request, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    n = purge_expired(db)
    log_action(db, "admin.purge", admin, "analysis", None, {"deleted": n}, request)
    return {"deleted": n}
