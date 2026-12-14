"""
Maps what the user says (English / Hinglish / Hindi / Marathi) to a medical
specialty and a search phrase for the places search.

This only chooses WHAT KIND of facility to look for. It is not a diagnosis.
"""

import re
from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class Specialty:
    key: str
    label: str          # shown to the user (English; facility data is English)
    search_term: str    # used in the places query
    place_type: str     # "hospital" or "doctor"


SPECIALTIES = {
    "eye": Specialty("eye", "Ophthalmology / Eye care", "eye hospital", "hospital"),
    "dental": Specialty("dental", "Dentistry", "dental clinic", "doctor"),
    "skin": Specialty("skin", "Dermatology / Skin care", "skin specialist dermatologist clinic", "doctor"),
    "ent": Specialty("ent", "ENT (ear, nose, throat)", "ENT specialist hospital", "doctor"),
    "heart": Specialty("heart", "Cardiology / Heart care", "cardiology hospital", "hospital"),
    "ortho": Specialty("ortho", "Orthopaedics / Bone and joint", "orthopedic hospital", "hospital"),
    "child": Specialty("child", "Paediatrics / Child care", "children hospital pediatrician", "hospital"),
    "women": Specialty("women", "Gynaecology / Women's health", "gynecologist maternity hospital", "hospital"),
    "physio": Specialty("physio", "Physiotherapy", "physiotherapy clinic", "doctor"),
    "neuro": Specialty("neuro", "Neurology / Brain and nerves", "neurologist hospital", "doctor"),
    "kidney": Specialty("kidney", "Kidney / Urology", "kidney hospital", "doctor"),
    "stomach": Specialty("stomach", "Gastroenterology / Stomach", "gastroenterologist hospital", "doctor"),
    "lung": Specialty("lung", "Pulmonology / Chest and lungs", "chest specialist hospital", "doctor"),
    "diabetes": Specialty("diabetes", "Diabetes / Hormones", "diabetes clinic", "doctor"),
    "cancer": Specialty("cancer", "Cancer care", "cancer hospital", "doctor"),
    "mental": Specialty("mental", "Mental health", "psychiatrist clinic", "doctor"),
    "general": Specialty("general", "General hospital", "hospital", "hospital"),
}

_KEYWORDS = [
    ("physio", r"\b(?:physio\w*|phy?s\w{0,3}th?er\w*|phys?co\w*th\w*)"),
    ("neuro", r"\b(?:neuro\w*|brain|nerves?|migraine|epilepsy|paralysis)\b"),
    ("kidney", r"\b(?:kidneys?|nephro\w*|urolog\w*|urinary|dialysis)\b"),
    ("stomach", r"\b(?:gastro\w*|stomach|liver|digest\w*|acidity)\b"),
    ("lung", r"\b(?:lungs?|pulmo\w*|asthma|tuberculosis|chest specialist)\b"),
    ("diabetes", r"\b(?:diabet\w*|thyroid|endocrin\w*|hormon\w*)\b"),
    ("cancer", r"\b(?:cancer|oncolog\w*|tumou?r)\b"),
    ("mental", r"\b(?:psychiatr\w*|psycholog\w*|psychotherap\w*|mental health|depression|anxiety)\b"),
    ("eye", r"\b(?:eye|eyes|ophthalm\w*|vision|aankh|aankhon|ankh|aankho|doka|dola|netra)\b|आँख|आंख|आँखों|डोळ|नेत्र"),
    ("dental", r"\b(?:dental|dentist|tooth|teeth|daant|dant|daat)\b|दांत|दाँत|दात"),
    ("skin", r"\b(?:skin|derma\w*|rash|twacha|tvacha)\b|त्वचा|त्वचेच"),
    ("ent", r"\b(?:ent|ear|ears|nose|throat|kaan|naak|gala|kan)\b|कान|नाक|गला|घसा"),
    ("heart", r"\b(?:heart|cardio\w*|dil)\b|हृदय|दिल"),
    ("ortho", r"\b(?:bone|bones|joint|joints|ortho\w*|fracture|haddi)\b|हड्डी|हाड"),
    ("child", r"\b(?:child|children|kid|kids|baby|paediatric\w*|pediatric\w*|bachcha|bachche)\b|बच्चा|बच्चे|मूल"),
    ("women", r"\b(?:gynae\w*|gynec\w*|maternity|pregnan\w*|women)\b|गर्भ|प्रसूति"),
]

_COMPILED = [(key, re.compile(pat, re.IGNORECASE)) for key, pat in _KEYWORDS]


def detect_specialty(text: str) -> Optional[Specialty]:
    """First matching specialty, or None if the text names none."""
    for key, pattern in _COMPILED:
        if pattern.search(text or ""):
            return SPECIALTIES[key]
    return None


def specialty_by_key(key: Optional[str]) -> Optional[Specialty]:
    return SPECIALTIES.get(key) if key else None
