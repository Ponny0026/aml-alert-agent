"""Deterministic evidence extraction.

Matching is done in plain code, not by the LLM: it must be repeatable and
explainable to an auditor. The LLM only weighs the evidence produced here.
"""
from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher

HONORIFICS = {"mr", "mrs", "ms", "dr", "prof", "sheikh", "haji", "sir"}
CORP_SUFFIXES = {"llc", "ltd", "limited", "inc", "as", "sa", "gmbh", "plc", "co", "corp", "company", "spzoo"}

# Common transliteration variants mapped to one canonical spelling.
VARIANTS = {
    "mohamed": "muhammad", "mohammed": "muhammad", "mohammad": "muhammad", "muhammed": "muhammad",
    "ahmed": "ahmad", "hasan": "hassan", "sayyid": "sayed", "said": "sayed", "el": "al",
    "dmitriy": "dmitry", "dmitri": "dmitry", "dmitrij": "dmitry", "volkonskiy": "volkonsky",
    "yusuf": "yousef", "youssef": "yousef",
}


def normalize_name(name: str, is_entity: bool = False) -> list[str]:
    """Lowercase, strip accents/punctuation, drop titles, unify transliterations."""
    text = unicodedata.normalize("NFKD", name)
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    text = re.sub(r"[^a-z0-9 ]+", " ", text.replace("-", " "))
    tokens = []
    for tok in text.split():
        if tok in HONORIFICS:
            continue
        if is_entity and tok in CORP_SUFFIXES:
            continue
        tokens.append(VARIANTS.get(tok, tok))
    return tokens


def _ratio(a: str, b: str) -> float:
    return SequenceMatcher(None, a, b).ratio()


def name_similarity(a: list[str], b: list[str]) -> int:
    """0-100. Blend of best token-to-token alignment and whole-string similarity."""
    if not a or not b:
        return 0
    short, long_ = (a, b) if len(a) <= len(b) else (b, a)
    token_score = sum(max(_ratio(t, u) for u in long_) for t in short) / len(short)
    # Penalise unmatched extra tokens a little (e.g. a middle name only on one side).
    coverage = len(short) / len(long_)
    full = _ratio(" ".join(sorted(a)), " ".join(sorted(b)))
    score = 0.6 * token_score * (0.85 + 0.15 * coverage) + 0.4 * full
    return round(score * 100)


def _missing_side(cust, wl) -> str:
    if not cust and not wl:
        return "both customer and watchlist"
    return "customer record" if not cust else "watchlist entry"


def compare_dob(cust: str | None, wl: str | None) -> dict:
    if not cust or not wl:
        return {"result": "MISSING", "detail": f"Date of birth unknown on {_missing_side(cust, wl)} (neutral)"}
    cy, wy = cust[:4], wl[:4]
    if len(cust) == 10 and len(wl) == 10:
        if cust == wl:
            return {"result": "EXACT", "detail": f"Both {cust}"}
        c_m, c_d, w_m, w_d = cust[5:7], cust[8:10], wl[5:7], wl[8:10]
        if cy == wy and c_m == w_d and c_d == w_m:
            return {"result": "PARTIAL", "detail": f"Same year, day/month transposed ({cust} vs {wl}) - possible data-entry error"}
        if cy == wy:
            return {"result": "PARTIAL", "detail": f"Same year only ({cust} vs {wl})"}
    if cy == wy:
        return {"result": "YEAR_MATCH", "detail": f"Year {cy} matches; full date not available on one side"}
    gap = abs(int(cy) - int(wy))
    return {"result": "MISMATCH", "detail": f"Birth years differ by {gap} years ({cy} vs {wy})"}


def compare_simple(cust: str | None, wl: str | None, label: str) -> dict:
    if not cust or not wl:
        return {"result": "MISSING", "detail": f"{label} unknown on {_missing_side(cust, wl)} (neutral)"}
    if re.sub(r"\W", "", cust).upper() == re.sub(r"\W", "", wl).upper():
        return {"result": "MATCH", "detail": f"{label} matches ({cust})"}
    return {"result": "MISMATCH", "detail": f"{label} differs ({cust} vs {wl})"}


# Points added to the risk score for each finding (name similarity contributes 45% of its value).
WEIGHTS = {
    "dob": {"EXACT": 25, "PARTIAL": 10, "YEAR_MATCH": 12, "MISSING": 5, "MISMATCH": -25},
    "nationality": {"MATCH": 10, "MISMATCH": -12, "MISSING": 0},
    "id_number": {"MATCH": 40, "MISMATCH": -20, "MISSING": 0},
    "type": {"MATCH": 0, "MISMATCH": -40, "MISSING": 0},
}


def score(features: dict) -> tuple[int, list[dict]]:
    """Transparent weighted risk score 0-100 with a per-factor breakdown."""
    contributions = [{"factor": "name_similarity", "points": round(features["name_similarity"] * 0.45, 1)}]
    for key in ("dob", "nationality", "id_number", "type"):
        result = features[key]["result"]
        contributions.append({"factor": f"{key}:{result}", "points": WEIGHTS[key][result]})
    total = sum(c["points"] for c in contributions)
    return max(0, min(100, round(total))), contributions
