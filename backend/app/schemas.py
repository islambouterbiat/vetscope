from __future__ import annotations

from datetime import date, datetime
from typing import Any

import re
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from .models import OrganismCategory, ProfileType, ReviewDecision, Role, SheetStatus


_EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}$")


def _check_email(v: str) -> str:
    v = v.strip().lower()
    if len(v) > 255 or not _EMAIL_RE.match(v):
        raise ValueError("Adresse e-mail invalide.")
    return v


# Vérification syntaxique (les domaines internes, ex. « .local », sont acceptés).
EmailStr = Annotated[str, AfterValidator(_check_email)]


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ----------------------------------------------------------------- auth
class RegisterIn(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=200)
    password: str = Field(min_length=1, max_length=200)
    profile_type: ProfileType = ProfileType.veterinarian
    organization: str | None = Field(default=None, max_length=200)
    accept_terms: bool


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class ForgotIn(BaseModel):
    email: EmailStr


class ResetIn(BaseModel):
    token: str
    password: str


class ChangePasswordIn(BaseModel):
    current_password: str
    new_password: str


class ProfileUpdateIn(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=200)
    organization: str | None = Field(default=None, max_length=200)
    profile_type: ProfileType | None = None
    locale: str | None = Field(default=None, pattern="^(fr|en|ar)$")


class UserOut(ORM):
    id: int
    email: str
    full_name: str
    role: Role
    profile_type: ProfileType
    organization: str | None
    can_validate_library: bool
    is_active: bool
    locale: str
    created_at: datetime
    last_login_at: datetime | None


class UserAdminUpdate(BaseModel):
    role: Role | None = None
    is_active: bool | None = None
    can_validate_library: bool | None = None
    full_name: str | None = None


# ---------------------------------------------------------- référentiels
class SpeciesOut(ORM):
    code: str
    name_fr: str
    name_en: str
    name_ar: str
    active: bool


class SampleTypeOut(SpeciesOut):
    pass


# --------------------------------------------------------- bibliothèque
class OrganismIn(BaseModel):
    scientific_name: str = Field(min_length=2, max_length=200)
    common_name: str | None = None
    category: OrganismCategory
    group_name: str | None = None
    morphology: str | None = None
    morphology_features: list[str] = []
    size_range: str | None = None
    preparation_techniques: str | None = None
    staining: str | None = None
    magnification: str | None = None
    diseases: str | None = None
    clinical_signs: str | None = None
    differentials: str | None = None
    confirmation_methods: str | None = None
    references: str | None = None
    notes: str | None = None
    species: list[str] = []
    sample_types: list[str] = []


class StatusChangeIn(BaseModel):
    status: SheetStatus
    comment: str | None = None


class ReferenceImageOut(ORM):
    id: int
    organism_id: int
    width: int
    height: int
    caption: str | None
    species_code: str | None
    sample_type_code: str | None
    technique: str | None
    stain: str | None
    magnification: str | None
    microscope: str | None
    source: str
    license: str
    credit: str | None
    source_group: str | None
    is_synthetic: bool
    is_active: bool
    quality: dict | None
    created_at: datetime
    url: str | None = None


class OrganismOut(ORM):
    id: int
    scientific_name: str
    common_name: str | None
    category: OrganismCategory
    group_name: str | None
    morphology: str | None
    morphology_features: list[str]
    size_range: str | None
    preparation_techniques: str | None
    staining: str | None
    magnification: str | None
    diseases: str | None
    clinical_signs: str | None
    differentials: str | None
    confirmation_methods: str | None
    references: str | None
    notes: str | None
    status: SheetStatus
    validated_at: datetime | None
    validated_by_name: str | None = None
    created_at: datetime
    updated_at: datetime
    species: list[SpeciesOut]
    sample_types: list[SampleTypeOut]
    images: list[ReferenceImageOut] = []
    image_count: int = 0
    cover_url: str | None = None


# ------------------------------------------------------------- analyses
class AnalysisImageOut(ORM):
    id: int
    position: int
    original_filename: str | None
    width: int
    height: int
    quality: dict | None
    result: dict | None
    url: str | None = None


class NoteOut(ORM):
    id: int
    text: str
    created_at: datetime
    author_name: str
    author_role: Role


class ReviewOut(ORM):
    id: int
    decision: ReviewDecision
    organism_id: int | None
    organism_name: str | None
    justification: str
    remarks: str | None
    created_at: datetime
    expert_name: str


class AnalysisSummary(ORM):
    id: int
    created_at: datetime
    species_code: str
    species_name: str
    sample_type_code: str
    sample_type_name: str
    case_reference: str | None
    status: str
    decision: str | None
    saved: bool
    top_candidate: str | None = None
    owner_name: str | None = None
    thumbnail_url: str | None = None


class AnalysisOut(ORM):
    id: int
    owner_id: int
    owner_name: str | None = None
    species_code: str
    species_name: str
    sample_type_code: str
    sample_type_name: str
    technique: str | None
    animal_age: str | None
    animal_breed: str | None
    origin: str | None
    case_reference: str | None
    sample_date: date | None
    remarks: str | None
    status: str
    saved: bool
    decision: str | None
    result: dict | None
    model_version: str | None
    expert_requested_at: datetime | None
    expert_request_message: str | None
    created_at: datetime
    images: list[AnalysisImageOut]
    notes: list[NoteOut]
    reviews: list[ReviewOut]
    reference_urls: dict[str, str] = {}
    can_review: bool = False


class NoteIn(BaseModel):
    text: str = Field(min_length=1, max_length=5000)


class ExpertRequestIn(BaseModel):
    message: str | None = Field(default=None, max_length=2000)


class ReviewIn(BaseModel):
    decision: ReviewDecision
    organism_id: int | None = None
    justification: str = Field(min_length=3, max_length=5000)
    remarks: str | None = Field(default=None, max_length=5000)
    add_to_library: bool = False  # proposer l'image comme référence (statut en attente)


class SettingsIn(BaseModel):
    values: dict[str, Any]


class AuditOut(ORM):
    id: int
    user_email: str | None
    action: str
    entity_type: str | None
    entity_id: str | None
    details: dict | None
    ip: str | None
    created_at: datetime


class Page(BaseModel):
    items: list[Any]
    total: int
    page: int
    page_size: int
