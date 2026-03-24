"""
Apprentice claim detection.

Detects apprentice riders from jockey name strings and returns
the claim weight in kg as a float.

Claim amounts (standard Australian racing):
  a1 = 3.0 kg  (< 15 winners)
  a2 = 2.0 kg
  a3 = 1.5 kg
  a4 = 0.5 kg
"""
from __future__ import annotations

import re

APPRENTICE_CLAIMS: dict[str, float] = {
    "a1": 3.0,
    "a2": 2.0,
    "a3": 1.5,
    "a4": 0.5,
}


def detect_apprentice_claim(jockey_name: str) -> float:
    """
    Detects apprentice claim from jockey name string.

    Handles formats:
      - 'Z Moore (a4)'
      - 'B Button (a1.5)'
      - 'J Smith a2'
      - 'T Lee (a 3)'

    Returns claim kg as float, 0.0 if not an apprentice.
    """
    if not jockey_name:
        return 0.0

    name_lower = jockey_name.lower()

    # Match patterns like (a4), (a1.5), a2, a 3
    match = re.search(r"a\s*(\d+\.?\d*)", name_lower)
    if not match:
        return 0.0

    raw_value = match.group(1).strip()
    code = "a" + raw_value  # e.g. "a4", "a1.5"

    # Direct lookup first
    if code in APPRENTICE_CLAIMS:
        return APPRENTICE_CLAIMS[code]

    # Handle non-standard like a1.5 — map to nearest bracket
    try:
        kg = float(raw_value)
    except ValueError:
        return 0.0

    if kg >= 3:
        return 3.0
    elif kg >= 2:
        return 2.0
    elif kg >= 1.5:
        return 1.5
    elif kg > 0:
        return 0.5

    return 0.0


def format_claim_label(claim_kg: float) -> str:
    """Returns a human-readable label for the claim amount."""
    if claim_kg == 0.0:
        return ""
    labels = {3.0: "a1 (3kg)", 2.0: "a2 (2kg)", 1.5: "a3 (1.5kg)", 0.5: "a4 (0.5kg)"}
    return labels.get(claim_kg, f"{claim_kg}kg")
