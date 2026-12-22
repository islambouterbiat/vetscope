from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from ..audit import client_ip, log_action
from ..config import get_settings
from ..db import get_db
from ..deps import get_current_user
from ..mailer import send_email
from ..models import Analysis, PasswordResetToken, Role, User
from ..schemas import (
    ChangePasswordIn,
    ForgotIn,
    LoginIn,
    ProfileUpdateIn,
    RegisterIn,
    ResetIn,
    UserOut,
)
from ..security import (
    SESSION_COOKIE,
    create_access_token,
    hash_password,
    login_limiter,
    new_reset_token,
    password_problems,
    reset_limiter,
    sha256_hex,
    verify_password,
)
from ..settings_store import get_setting

router = APIRouter(prefix="/api/auth", tags=["Authentification"])

# Hachage factice : temps de réponse identique que le compte existe ou non.
_DUMMY_HASH = hash_password("dummy-password-0")


def _framed() -> bool:
    return bool(get_settings().frame_ancestors.strip())


def _cookie_options() -> dict:
    if _framed():
        # Application affichée dans un cadre d'un autre site (démo) : cookie
        # SameSite=None + Partitioned (CHIPS), accepté par les navigateurs qui
        # bloquent les cookies tiers. La protection CSRF repose sur l'en-tête
        # X-Requested-With.
        return {"secure": True, "samesite": "none"}
    return {"secure": get_settings().cookie_secure, "samesite": "lax"}


def _partition_cookies(response: Response) -> None:
    """Ajoute l'attribut Partitioned (non géré par Starlette avant Python 3.14)."""
    if not _framed():
        return
    raw = response.raw_headers  # modifié sur place : `headers` partage cette liste
    for i, (k, v) in enumerate(raw):
        if k == b"set-cookie" and b"Partitioned" not in v:
            raw[i] = (k, v + b"; Partitioned")


def _set_session(response: Response, user: User) -> None:
    s = get_settings()
    response.set_cookie(
        SESSION_COOKIE,
        create_access_token(user.id, user.token_version),
        max_age=s.access_token_minutes * 60,
        httponly=True,
        path="/",
        **_cookie_options(),
    )
    _partition_cookies(response)


@router.post("/register", response_model=UserOut, status_code=201)
def register(data: RegisterIn, request: Request, response: Response, db: Session = Depends(get_db)):
    if not get_setting(db, "registration_open"):
        raise HTTPException(403, "Les inscriptions sont actuellement fermées.")
    if not data.accept_terms:
        raise HTTPException(422, "Vous devez accepter les conditions d'utilisation.")
    problems = password_problems(data.password)
    if problems:
        raise HTTPException(422, "Mot de passe trop faible : " + " ".join(problems))
    email = data.email.lower()
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(409, "Un compte existe déjà avec cette adresse e-mail.")
    user = User(
        email=email,
        full_name=data.full_name.strip(),
        password_hash=hash_password(data.password),
        role=Role.user,  # le rôle n'est JAMAIS choisi par l'utilisateur
        profile_type=data.profile_type,
        organization=data.organization,
    )
    db.add(user)
    db.commit()
    log_action(db, "auth.register", user, "user", user.id, request=request)
    _set_session(response, user)
    return user


@router.post("/login", response_model=UserOut)
def login(data: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    email = data.email.lower()
    key = f"{client_ip(request)}|{email}"
    if not login_limiter.hit(key):
        raise HTTPException(429, "Trop de tentatives. Réessayez dans quelques minutes.")
    user = db.query(User).filter(User.email == email).first()
    ok = verify_password(data.password, user.password_hash if user else _DUMMY_HASH)
    if not user or not ok:
        log_action(db, "auth.login_failed", None, "user", None, {"email": email}, request, user_email=email)
        raise HTTPException(401, "Adresse e-mail ou mot de passe incorrect.")
    if not user.is_active:
        log_action(db, "auth.login_blocked", user, "user", user.id, request=request)
        raise HTTPException(403, "Ce compte est désactivé. Contactez un administrateur.")
    login_limiter.reset(key)
    user.last_login_at = datetime.now(timezone.utc)
    db.commit()
    log_action(db, "auth.login", user, "user", user.id, request=request)
    _set_session(response, user)
    return user


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response, db: Session = Depends(get_db),
           user: User = Depends(get_current_user)):
    log_action(db, "auth.logout", user, "user", user.id, request=request)
    response.delete_cookie(SESSION_COOKIE, path="/", httponly=True, **_cookie_options())
    _partition_cookies(response)


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return user


@router.patch("/me", response_model=UserOut)
def update_profile(data: ProfileUpdateIn, request: Request, db: Session = Depends(get_db),
                   user: User = Depends(get_current_user)):
    for field, value in data.model_dump(exclude_unset=True).items():
        if value is not None:
            setattr(user, field, value.strip() if isinstance(value, str) else value)
    db.commit()
    log_action(db, "user.profile_update", user, "user", user.id, request=request)
    return user


@router.post("/change-password", status_code=204)
def change_password(data: ChangePasswordIn, request: Request, response: Response,
                    db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    if not verify_password(data.current_password, user.password_hash):
        raise HTTPException(400, "Mot de passe actuel incorrect.")
    problems = password_problems(data.new_password)
    if problems:
        raise HTTPException(422, "Mot de passe trop faible : " + " ".join(problems))
    user.password_hash = hash_password(data.new_password)
    user.token_version += 1  # invalide les autres sessions
    db.commit()
    log_action(db, "auth.password_change", user, "user", user.id, request=request)
    _set_session(response, user)


@router.post("/forgot-password", status_code=202)
def forgot_password(data: ForgotIn, request: Request, db: Session = Depends(get_db)):
    """Réponse identique que le compte existe ou non (pas d'énumération)."""
    email = data.email.lower()
    if not reset_limiter.hit(f"{client_ip(request)}|{email}"):
        raise HTTPException(429, "Trop de demandes. Réessayez plus tard.")
    user = db.query(User).filter(User.email == email, User.is_active.is_(True)).first()
    if user:
        token, token_hash = new_reset_token()
        db.add(PasswordResetToken(
            user_id=user.id, token_hash=token_hash,
            expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        ))
        db.commit()
        link = f"{get_settings().public_url}/reinitialiser-mot-de-passe?token={token}"
        send_email(
            db, user.email, "VETSCOPE AI — Réinitialisation du mot de passe",
            f"Bonjour {user.full_name},\n\nPour choisir un nouveau mot de passe, ouvrez ce lien "
            f"(valable 1 heure) :\n{link}\n\nSi vous n'êtes pas à l'origine de cette demande, ignorez ce message.",
        )
        log_action(db, "auth.password_reset_requested", user, "user", user.id, request=request)
    return {"detail": "Si un compte correspond à cette adresse, un e-mail de réinitialisation a été envoyé."}


@router.post("/reset-password", status_code=204)
def reset_password(data: ResetIn, request: Request, db: Session = Depends(get_db)):
    row = db.query(PasswordResetToken).filter(
        PasswordResetToken.token_hash == sha256_hex(data.token.encode())
    ).first()
    now = datetime.now(timezone.utc)
    if not row or row.used_at or _aware(row.expires_at) < now:
        raise HTTPException(400, "Lien invalide ou expiré. Faites une nouvelle demande.")
    problems = password_problems(data.password)
    if problems:
        raise HTTPException(422, "Mot de passe trop faible : " + " ".join(problems))
    user = db.get(User, row.user_id)
    user.password_hash = hash_password(data.password)
    user.token_version += 1
    row.used_at = now
    db.commit()
    log_action(db, "auth.password_reset", user, "user", user.id, request=request)


@router.get("/export")
def export_my_data(request: Request, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Export des données personnelles et des analyses de l'utilisateur (JSON)."""
    analyses = db.query(Analysis).filter(Analysis.owner_id == user.id).all()
    log_action(db, "user.data_export", user, "user", user.id, request=request)
    return {
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "user": UserOut.model_validate(user).model_dump(mode="json"),
        "analyses": [
            {
                "id": a.id, "created_at": a.created_at.isoformat(), "species": a.species_code,
                "sample_type": a.sample_type_code, "technique": a.technique,
                "case_reference": a.case_reference, "remarks": a.remarks, "status": a.status.value,
                "saved": a.saved, "decision": a.decision.value if a.decision else None,
                "result": a.result, "notes": [n.text for n in a.notes],
                "reviews": [{"decision": r.decision.value, "justification": r.justification} for r in a.reviews],
            }
            for a in analyses
        ],
    }


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
