"""Référentiels : espèces et types de prélèvements (structure extensible)."""
from __future__ import annotations

from sqlalchemy.orm import Session

from .models import SampleType, Species

SPECIES = [
    # code, fr, en, ar, actif en V1
    ("bovine", "Bovins", "Cattle", "الأبقار", True),
    ("ovine", "Ovins", "Sheep", "الأغنام", True),
    ("caprine", "Caprins", "Goats", "الماعز", True),
    ("canine", "Chiens", "Dogs", "الكلاب", True),
    ("feline", "Chats", "Cats", "القطط", True),
    ("poultry", "Volailles", "Poultry", "الدواجن", True),
    ("equine", "Chevaux", "Horses", "الخيول", False),  # phase 2
    ("rabbit", "Lapins", "Rabbits", "الأرانب", False),  # phase 2
]

SAMPLE_TYPES = [
    ("feces", "Fèces / prélèvement intestinal (parasites digestifs)", "Faeces / intestinal sample",
     "البراز / عينة معوية", True),
    ("blood", "Sang (parasites sanguins)", "Blood (blood parasites)", "الدم (طفيليات الدم)", True),
    ("skin", "Peau et raclage cutané", "Skin and skin scraping", "الجلد والكشط الجلدي", True),
    ("mycology", "Prélèvement mycologique (champignons, spores, filaments)",
     "Mycological sample (fungi, spores, hyphae)", "عينة فطرية (فطريات، أبواغ، خيوط)", True),
]

TECHNIQUES = [
    "Examen direct", "Flottaison", "Méthode de McMaster", "Sédimentation", "Baermann",
    "Frottis sanguin — May-Grünwald-Giemsa", "Frottis sanguin — Diff-Quik", "Raclage cutané profond",
    "Raclage cutané superficiel", "Calque cutané (scotch test)", "Éclaircissement au KOH",
    "Bleu coton au lactophénol", "Culture fongique", "Autre",
]


def ensure_referential(db: Session) -> None:
    for i, (code, fr, en, ar, active) in enumerate(SPECIES):
        if db.get(Species, code) is None:
            db.add(Species(code=code, name_fr=fr, name_en=en, name_ar=ar, active=active, sort_order=i))
    for i, (code, fr, en, ar, active) in enumerate(SAMPLE_TYPES):
        if db.get(SampleType, code) is None:
            db.add(SampleType(code=code, name_fr=fr, name_en=en, name_ar=ar, active=active, sort_order=i))
    db.commit()
