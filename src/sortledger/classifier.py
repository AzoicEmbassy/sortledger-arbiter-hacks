"""Deterministic rule-based classification for common waste-stream items."""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Literal, TypedDict

Category = Literal[
    "recyclable", "e_waste", "compostable", "reuse", "hazardous", "unknown"
]


class Classification(TypedDict):
    """Normalized item classification stored in the ledger."""

    item: str
    material: str
    epr_code: str
    category: Category
    material_status: str
    epr_code_status: str
    contamination_risk: int


_MATERIAL_ALIASES = {
    "pet": "PET",
    "pete": "PET",
    "pet plastic": "PET",
    "1": "PET",
    "hdpe": "HDPE",
    "hdpe plastic": "HDPE",
    "2": "HDPE",
    "plastic": "plastic",
    "paper": "paper",
    "cardboard": "cardboard",
    "corrugated cardboard": "cardboard",
    "glass": "glass",
    "aluminum": "aluminum",
    "aluminium": "aluminum",
    "steel": "steel",
    "tin": "steel",
    "carton": "carton",
    "paperboard carton": "carton",
    "compostable": "compostable",
    "pla": "compostable",
    "bagasse": "compostable",
    "food scraps": "compostable",
    "lithium ion": "e_waste",
    "lithium-ion": "e_waste",
    "battery": "e_waste",
    "electronics": "e_waste",
    "cable": "e_waste",
    "wire": "e_waste",
    "mixed": "mixed",
    "mixed materials": "mixed",
    "composite": "mixed",
    "unknown": "unknown",
}
_EPR_FAMILIES = {
    "PET": "PET",
    "HDPE": "HDPE",
    "PLASTIC": "plastic",
    "PAPER": "paper",
    "CARDBOARD": "cardboard",
    "GLASS": "glass",
    "ALUMINUM": "aluminum",
    "STEEL": "steel",
    "CARTON": "carton",
    "COMPOSTABLE": "compostable",
}
_EPR_PATTERN = re.compile(r"EPR-([A-Z]+)-([A-Z0-9]{2,})", re.IGNORECASE)
_BASE_RISK = {
    "recyclable": 10,
    "e_waste": 25,
    "compostable": 15,
    "reuse": 5,
    "hazardous": 30,
    "unknown": 65,
}
_DIVERTED_CATEGORIES = {
    "recyclable",
    "e_waste",
    "compostable",
    "reuse",
    "hazardous",
}


def _material_key(value: str) -> str:
    """Normalize material labels while preserving common hyphenated names."""
    return re.sub(r"\s+", " ", value.strip().casefold())


def _material_family(value: str) -> str | None:
    """Return a known material family for an explicit material label."""
    return _MATERIAL_ALIASES.get(_material_key(value))


def _contains_any(text: str, terms: tuple[str, ...]) -> bool:
    """Match complete words or phrases instead of accidental substrings."""
    return any(
        re.search(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", text) is not None
        for term in terms
    )


def _infer_item_family(item: str) -> str | None:
    """Infer an obvious material family from an item's label."""
    text = item.casefold()
    for family, terms in (
        ("PET", ("pet", "pete")),
        ("HDPE", ("hdpe",)),
        ("aluminum", ("aluminum", "aluminium")),
        ("steel", ("steel", "tin can")),
        ("glass", ("glass",)),
        ("cardboard", ("cardboard", "corrugated")),
        ("paper", ("paper",)),
        ("carton", ("carton",)),
        ("plastic", ("plastic",)),
        ("compostable", ("compostable", "bagasse", "food scraps", "pla")),
        ("e_waste", ("battery", "batteries", "cable", "wire", "electronics", "charger")),
    ):
        if _contains_any(text, terms):
            return family
    return None


def _classify_category(item: str, material_family: str | None) -> Category:
    """Apply priority-ordered rules so overlapping descriptions stay predictable."""
    text = item.casefold()
    if _contains_any(text, ("chemical", "paint", "solvent", "pesticide", "aerosol")):
        return "hazardous"
    if material_family == "e_waste" or _contains_any(
        text, ("battery", "batteries", "cable", "wire", "electronics", "charger", "laptop", "phone")
    ):
        return "e_waste"
    if material_family == "compostable" or _contains_any(
        text, ("compostable", "bagasse", "food scraps", "food waste")
    ):
        return "compostable"
    if _contains_any(text, ("reusable", "returnable", "refillable", "reuse", "tote")):
        return "reuse"
    if material_family in {"mixed", "unknown"}:
        return "unknown"
    if material_family in {
        "PET", "HDPE", "plastic", "paper", "cardboard", "glass", "aluminum", "steel", "carton"
    }:
        return "recyclable"
    inferred_family = _infer_item_family(item)
    if inferred_family in {
        "PET", "HDPE", "plastic", "paper", "cardboard", "glass", "aluminum", "steel", "carton"
    }:
        return "recyclable"
    return "unknown"


def _check_epr_code(code: str, material_family: str | None) -> str:
    """Check EPR code shape and whether its declared family matches the material."""
    if not code:
        return "missing"
    match = _EPR_PATTERN.fullmatch(code.strip())
    if not match or match.group(1).upper() not in _EPR_FAMILIES:
        return "invalid"
    if material_family is None or material_family in {"mixed", "unknown"}:
        return "material_missing"
    code_family = _EPR_FAMILIES[match.group(1).upper()]
    if code_family == material_family or (
        material_family in {"PET", "HDPE"} and code_family == "plastic"
    ):
        return "valid"
    if material_family == "plastic" and code_family in {"PET", "HDPE"}:
        return "valid"
    return "mismatch"


def classify_item(item: Mapping[str, str]) -> Classification:
    """Classify one input row and attach material/EPR checks and risk score.

    The risk score is an integer from 0 to 100. Missing or unsupported material
    information and absent or inconsistent EPR codes increase the score.
    """
    name = item.get("item", "")
    material = item.get("material", "")
    epr_code = item.get("epr_code", "")
    if not all(isinstance(value, str) for value in (name, material, epr_code)):
        raise ValueError("item, material, and epr_code must be strings")
    name = name.strip()
    if not name:
        raise ValueError("item must be a non-empty string")
    material = material.strip()
    epr_code = epr_code.strip()

    material_family = _material_family(material) if material else None
    material_status = (
        "missing" if not material else "recognized" if material_family else "unrecognized"
    )
    category = _classify_category(name, material_family or _infer_item_family(name))
    epr_code_status = _check_epr_code(epr_code, material_family)

    risk = _BASE_RISK[category]
    if material_status == "missing":
        risk += 15
    elif material_status == "unrecognized":
        risk += 20
    if epr_code_status == "missing":
        risk += 10
    elif epr_code_status != "valid":
        risk += 25
    if category == "unknown":
        risk += 10

    return {
        "item": name,
        "material": material,
        "epr_code": epr_code,
        "category": category,
        "material_status": material_status,
        "epr_code_status": epr_code_status,
        "contamination_risk": min(risk, 100),
    }


def is_diverted(category: str) -> bool:
    """Return whether a classified item is assigned to a managed waste stream."""
    return category in _DIVERTED_CATEGORIES
