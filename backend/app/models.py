"""Modèle de données VETSCOPE AI (SQLAlchemy 2.0).

Compatible SQLite (développement) et PostgreSQL (production). Les migrations
sont gérées par Alembic (voir `alembic/`).
"""
from __future__ import annotations

import enum
from datetime import date, datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    LargeBinary,
    String,
    Table,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import TypeDecorator

from .db import Base


class UTCDateTime(TypeDecorator):
    """Horodatage toujours en UTC « aware » (SQLite ne conserve pas le fuseau)."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is not None and value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value

    def process_result_value(self, value, dialect):
        if value is not None and value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Role(str, enum.Enum):
    user = "user"  # vétérinaire ou étudiant
    expert = "expert"  # expert / validateur
    admin = "admin"


class ProfileType(str, enum.Enum):
    veterinarian = "veterinarian"
    student = "student"
    laboratory = "laboratory"
    other = "other"


class OrganismCategory(str, enum.Enum):
    parasite = "parasite"
    fungus = "fungus"
    other = "other"


class SheetStatus(str, enum.Enum):
    draft = "draft"  # Brouillon
    pending_review = "pending_review"  # En attente de vérification
    validated = "validated"  # Validée / Publiée
    archived = "archived"  # Archivée


class AnalysisStatus(str, enum.Enum):
    completed = "completed"  # résultat produit
    pending_expert = "pending_expert"  # vérification demandée
    expert_verified = "expert_verified"  # expert : confirmé ou corrigé
    expert_inconclusive = "expert_inconclusive"  # expert : non concluant / rejeté


class Decision(str, enum.Enum):
    match = "match"  # correspondance probable (à confirmer)
    uncertain = "uncertain"  # résultat incertain
    out_of_domain = "out_of_domain"  # hors du domaine connu
    poor_quality = "poor_quality"  # qualité insuffisante
    no_reference = "no_reference"  # aucune référence disponible


class ReviewDecision(str, enum.Enum):
    confirmed = "confirmed"
    corrected = "corrected"
    inconclusive = "inconclusive"
    rejected = "rejected"


# ---------------------------------------------------------------- utilisateurs
class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(200))
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[Role] = mapped_column(Enum(Role, native_enum=False), default=Role.user)
    profile_type: Mapped[ProfileType] = mapped_column(
        Enum(ProfileType, native_enum=False), default=ProfileType.veterinarian
    )
    organization: Mapped[str | None] = mapped_column(String(200))
    # Un expert peut recevoir le droit de valider les fiches de la bibliothèque.
    can_validate_library: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    locale: Mapped[str] = mapped_column(String(8), default="fr")
    token_version: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    last_login_at: Mapped[datetime | None] = mapped_column(UTCDateTime())


class PasswordResetToken(Base):
    __tablename__ = "password_reset_tokens"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    token_hash: Mapped[str] = mapped_column(String(128), unique=True)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime())
    used_at: Mapped[datetime | None] = mapped_column(UTCDateTime())


# ------------------------------------------------------------ référentiels
class Species(Base):
    __tablename__ = "species"

    code: Mapped[str] = mapped_column(String(32), primary_key=True)
    name_fr: Mapped[str] = mapped_column(String(100))
    name_en: Mapped[str] = mapped_column(String(100))
    name_ar: Mapped[str] = mapped_column(String(100))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)


class SampleType(Base):
    __tablename__ = "sample_types"

    code: Mapped[str] = mapped_column(String(32), primary_key=True)
    name_fr: Mapped[str] = mapped_column(String(150))
    name_en: Mapped[str] = mapped_column(String(150))
    name_ar: Mapped[str] = mapped_column(String(150))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)


organism_species = Table(
    "organism_species",
    Base.metadata,
    Column("organism_id", ForeignKey("organisms.id", ondelete="CASCADE"), primary_key=True),
    Column("species_code", ForeignKey("species.code"), primary_key=True),
)

organism_sample_types = Table(
    "organism_sample_types",
    Base.metadata,
    Column("organism_id", ForeignKey("organisms.id", ondelete="CASCADE"), primary_key=True),
    Column("sample_type_code", ForeignKey("sample_types.code"), primary_key=True),
)


# ------------------------------------------------------------ bibliothèque
class Organism(Base):
    """Fiche scientifique de la bibliothèque microscopique privée."""

    __tablename__ = "organisms"

    id: Mapped[int] = mapped_column(primary_key=True)
    scientific_name: Mapped[str] = mapped_column(String(200), index=True)
    common_name: Mapped[str | None] = mapped_column(String(200))
    category: Mapped[OrganismCategory] = mapped_column(
        Enum(OrganismCategory, native_enum=False)
    )
    group_name: Mapped[str | None] = mapped_column(String(200))  # ex. Nématodes, Coccidies
    morphology: Mapped[str | None] = mapped_column(Text)
    # Liste de critères morphologiques structurés (affichés dans les résultats).
    morphology_features: Mapped[list] = mapped_column(JSON, default=list)
    size_range: Mapped[str | None] = mapped_column(String(200))
    preparation_techniques: Mapped[str | None] = mapped_column(Text)
    staining: Mapped[str | None] = mapped_column(String(200))
    magnification: Mapped[str | None] = mapped_column(String(100))
    diseases: Mapped[str | None] = mapped_column(Text)
    clinical_signs: Mapped[str | None] = mapped_column(Text)
    differentials: Mapped[str | None] = mapped_column(Text)
    confirmation_methods: Mapped[str | None] = mapped_column(Text)
    references: Mapped[str | None] = mapped_column(Text)  # bibliographie
    notes: Mapped[str | None] = mapped_column(Text)

    status: Mapped[SheetStatus] = mapped_column(
        Enum(SheetStatus, native_enum=False), default=SheetStatus.draft, index=True
    )
    validated_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    validated_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), default=utcnow, onupdate=utcnow
    )

    species: Mapped[list[Species]] = relationship(secondary=organism_species, lazy="selectin")
    sample_types: Mapped[list[SampleType]] = relationship(
        secondary=organism_sample_types, lazy="selectin"
    )
    images: Mapped[list["ReferenceImage"]] = relationship(
        back_populates="organism", cascade="all, delete-orphan", lazy="selectin"
    )
    validated_by: Mapped[User | None] = relationship(foreign_keys=[validated_by_id])


class ReferenceImage(Base):
    __tablename__ = "reference_images"

    id: Mapped[int] = mapped_column(primary_key=True)
    organism_id: Mapped[int] = mapped_column(ForeignKey("organisms.id", ondelete="CASCADE"))
    storage_key: Mapped[str] = mapped_column(String(255))  # image d'affichage (sans métadonnées)
    original_key: Mapped[str | None] = mapped_column(String(255))  # fichier original intact
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    width: Mapped[int] = mapped_column(Integer)
    height: Mapped[int] = mapped_column(Integer)
    caption: Mapped[str | None] = mapped_column(String(300))
    species_code: Mapped[str | None] = mapped_column(ForeignKey("species.code"))
    sample_type_code: Mapped[str | None] = mapped_column(ForeignKey("sample_types.code"))
    technique: Mapped[str | None] = mapped_column(String(150))
    stain: Mapped[str | None] = mapped_column(String(150))
    magnification: Mapped[str | None] = mapped_column(String(50))
    microscope: Mapped[str | None] = mapped_column(String(150))
    # Provenance et droits d'utilisation (obligatoires).
    source: Mapped[str] = mapped_column(String(300))
    license: Mapped[str] = mapped_column(String(200))
    credit: Mapped[str | None] = mapped_column(String(200))
    # Groupe de provenance (cas / animal / lot) utilisé pour séparer
    # correctement entraînement / validation / test.
    source_group: Mapped[str | None] = mapped_column(String(100), index=True)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    quality: Mapped[dict | None] = mapped_column(JSON)
    embedding: Mapped[bytes | None] = mapped_column(LargeBinary)
    embedder_version: Mapped[str | None] = mapped_column(String(50))
    from_analysis_id: Mapped[int | None] = mapped_column(Integer)
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)

    organism: Mapped[Organism] = relationship(back_populates="images")


# ------------------------------------------------------------- analyses
class Analysis(Base):
    __tablename__ = "analyses"

    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    species_code: Mapped[str] = mapped_column(ForeignKey("species.code"))
    sample_type_code: Mapped[str] = mapped_column(ForeignKey("sample_types.code"))
    technique: Mapped[str | None] = mapped_column(String(150))
    animal_age: Mapped[str | None] = mapped_column(String(50))
    animal_breed: Mapped[str | None] = mapped_column(String(100))
    origin: Mapped[str | None] = mapped_column(String(200))
    case_reference: Mapped[str | None] = mapped_column(String(100))
    sample_date: Mapped[date | None] = mapped_column(Date)
    remarks: Mapped[str | None] = mapped_column(Text)

    status: Mapped[AnalysisStatus] = mapped_column(
        Enum(AnalysisStatus, native_enum=False), default=AnalysisStatus.completed, index=True
    )
    saved: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    decision: Mapped[Decision | None] = mapped_column(Enum(Decision, native_enum=False))
    result: Mapped[dict | None] = mapped_column(JSON)
    model_version: Mapped[str | None] = mapped_column(String(80))
    expert_requested_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    expert_request_message: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), default=utcnow, onupdate=utcnow
    )

    owner: Mapped[User] = relationship()
    species: Mapped[Species] = relationship(lazy="joined")
    sample_type: Mapped[SampleType] = relationship(lazy="joined")
    images: Mapped[list["AnalysisImage"]] = relationship(
        back_populates="analysis", cascade="all, delete-orphan", lazy="selectin",
        order_by="AnalysisImage.position",
    )
    notes: Mapped[list["AnalysisNote"]] = relationship(
        back_populates="analysis", cascade="all, delete-orphan", lazy="selectin",
        order_by="AnalysisNote.created_at",
    )
    reviews: Mapped[list["ExpertReview"]] = relationship(
        back_populates="analysis", cascade="all, delete-orphan", lazy="selectin",
        order_by="ExpertReview.created_at",
    )


class AnalysisImage(Base):
    __tablename__ = "analysis_images"

    id: Mapped[int] = mapped_column(primary_key=True)
    analysis_id: Mapped[int] = mapped_column(ForeignKey("analyses.id", ondelete="CASCADE"))
    position: Mapped[int] = mapped_column(Integer, default=0)
    storage_key: Mapped[str] = mapped_column(String(255))
    original_key: Mapped[str | None] = mapped_column(String(255))
    original_filename: Mapped[str | None] = mapped_column(String(255))
    sha256: Mapped[str] = mapped_column(String(64))
    width: Mapped[int] = mapped_column(Integer)
    height: Mapped[int] = mapped_column(Integer)
    quality: Mapped[dict | None] = mapped_column(JSON)
    result: Mapped[dict | None] = mapped_column(JSON)
    embedding: Mapped[bytes | None] = mapped_column(LargeBinary)

    analysis: Mapped[Analysis] = relationship(back_populates="images")


class AnalysisNote(Base):
    __tablename__ = "analysis_notes"

    id: Mapped[int] = mapped_column(primary_key=True)
    analysis_id: Mapped[int] = mapped_column(ForeignKey("analyses.id", ondelete="CASCADE"))
    author_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    text: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)

    analysis: Mapped[Analysis] = relationship(back_populates="notes")
    author: Mapped[User] = relationship(lazy="joined")


class ExpertReview(Base):
    """Décision d'un expert. Plusieurs décisions = historique des corrections."""

    __tablename__ = "expert_reviews"

    id: Mapped[int] = mapped_column(primary_key=True)
    analysis_id: Mapped[int] = mapped_column(ForeignKey("analyses.id", ondelete="CASCADE"))
    expert_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    decision: Mapped[ReviewDecision] = mapped_column(Enum(ReviewDecision, native_enum=False))
    organism_id: Mapped[int | None] = mapped_column(ForeignKey("organisms.id", ondelete="SET NULL"))
    justification: Mapped[str] = mapped_column(Text)
    remarks: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)

    analysis: Mapped[Analysis] = relationship(back_populates="reviews")
    expert: Mapped[User] = relationship(lazy="joined")
    organism: Mapped[Organism | None] = relationship(lazy="joined")


# ---------------------------------------------------------- administration
class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    user_email: Mapped[str | None] = mapped_column(String(255))
    action: Mapped[str] = mapped_column(String(80), index=True)
    entity_type: Mapped[str | None] = mapped_column(String(50))
    entity_id: Mapped[str | None] = mapped_column(String(50))
    details: Mapped[dict | None] = mapped_column(JSON)
    ip: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, index=True)


class AppSetting(Base):
    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    value: Mapped[dict | list | str | int | float | bool | None] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), default=utcnow, onupdate=utcnow
    )


class EmailOutbox(Base):
    """E-mails émis (trace ; utile en développement sans SMTP)."""

    __tablename__ = "email_outbox"

    id: Mapped[int] = mapped_column(primary_key=True)
    to: Mapped[str] = mapped_column(String(255))
    subject: Mapped[str] = mapped_column(String(255))
    body: Mapped[str] = mapped_column(Text)
    sent: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


