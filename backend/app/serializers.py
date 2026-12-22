"""Conversion des objets en réponses API (avec URL signées pour les images)."""
from __future__ import annotations

from .models import Analysis, Organism, ReferenceImage, Role, User
from .schemas import (
    AnalysisImageOut,
    AnalysisOut,
    AnalysisSummary,
    NoteOut,
    OrganismOut,
    ReferenceImageOut,
    ReviewOut,
)
from .security import sign_file_key


def ref_image_url(image_id: int) -> str:
    return f"/api/files/reference/{image_id}?sig={sign_file_key('reference', image_id)}"


def analysis_image_url(image_id: int) -> str:
    return f"/api/files/analysis/{image_id}?sig={sign_file_key('analysis', image_id)}"


def reference_image_out(img: ReferenceImage) -> ReferenceImageOut:
    out = ReferenceImageOut.model_validate(img)
    out.url = ref_image_url(img.id)
    return out


def organism_out(o: Organism, with_images: bool = True, include_inactive: bool = False) -> OrganismOut:
    out = OrganismOut.model_validate(o, from_attributes=True)
    active = [i for i in o.images if i.is_active]
    shown = list(o.images) if include_inactive else active
    out.image_count = len(active)
    out.images = [reference_image_out(i) for i in shown] if with_images else []
    out.cover_url = ref_image_url(active[0].id) if active else None
    out.validated_by_name = o.validated_by.full_name if o.validated_by else None
    return out


def analysis_summary(a: Analysis, include_owner: bool = False) -> AnalysisSummary:
    top = None
    if a.result and a.result.get("candidates"):
        top = a.result["candidates"][0]["scientific_name"]
    return AnalysisSummary(
        id=a.id,
        created_at=a.created_at,
        species_code=a.species_code,
        species_name=a.species.name_fr,
        sample_type_code=a.sample_type_code,
        sample_type_name=a.sample_type.name_fr,
        case_reference=a.case_reference,
        status=a.status.value,
        decision=a.decision.value if a.decision else None,
        saved=a.saved,
        top_candidate=top,
        owner_name=a.owner.full_name if include_owner else None,
        thumbnail_url=analysis_image_url(a.images[0].id) if a.images else None,
    )


def analysis_out(a: Analysis, viewer: User) -> AnalysisOut:
    ref_urls: dict[str, str] = {}
    for c in (a.result or {}).get("candidates", []):
        for rid in c.get("reference_image_ids", []):
            ref_urls[str(rid)] = ref_image_url(rid)
    return AnalysisOut(
        id=a.id,
        owner_id=a.owner_id,
        owner_name=a.owner.full_name if viewer.id != a.owner_id else None,
        species_code=a.species_code,
        species_name=a.species.name_fr,
        sample_type_code=a.sample_type_code,
        sample_type_name=a.sample_type.name_fr,
        technique=a.technique,
        animal_age=a.animal_age,
        animal_breed=a.animal_breed,
        origin=a.origin,
        case_reference=a.case_reference,
        sample_date=a.sample_date,
        remarks=a.remarks,
        status=a.status.value,
        saved=a.saved,
        decision=a.decision.value if a.decision else None,
        result=a.result,
        model_version=a.model_version,
        expert_requested_at=a.expert_requested_at,
        expert_request_message=a.expert_request_message,
        created_at=a.created_at,
        images=[
            AnalysisImageOut(
                id=i.id, position=i.position, original_filename=i.original_filename,
                width=i.width, height=i.height, quality=i.quality, result=i.result,
                url=analysis_image_url(i.id),
            )
            for i in a.images
        ],
        notes=[
            NoteOut(id=n.id, text=n.text, created_at=n.created_at,
                    author_name=n.author.full_name, author_role=n.author.role)
            for n in a.notes
        ],
        reviews=[
            ReviewOut(id=r.id, decision=r.decision, organism_id=r.organism_id,
                      organism_name=r.organism.scientific_name if r.organism else None,
                      justification=r.justification, remarks=r.remarks,
                      created_at=r.created_at, expert_name=r.expert.full_name)
            for r in a.reviews
        ],
        reference_urls=ref_urls,
        can_review=viewer.role in (Role.expert, Role.admin) and a.expert_requested_at is not None,
    )
