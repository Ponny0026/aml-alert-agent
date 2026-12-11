"""The multi-step adjudication workflow.

1. Normalize   - clean names, transliteration variants          (code)
2. Compare     - name / DOB / nationality / ID / entity type     (code)
3. Context     - KYC notes, adverse media, prior decisions       (data lookup)
4. Score       - transparent weighted risk score                 (code)
5. Adjudicate  - LLM weighs evidence -> decision + rationale     (LLM, schema-validated)
6. Guardrails  - compliance policy decides the final route       (code, always wins over LLM)
7. Audit       - full trace stored for regulators                (code)
"""
from __future__ import annotations

import hashlib
import json
import time
from datetime import datetime, timezone
from typing import Callable

from . import matching
from .llm import LLMError, OllamaClient, validate_decision

AUTO_CLOSE_MIN_CONFIDENCE = 0.80
AUTO_CLOSE_MAX_SCORE = 45

SYSTEM_PROMPT = """You are an AML sanctions-screening analyst at a bank.
You review one screening alert: a bank customer whose name was flagged against a watchlist entry.
Decide if the customer IS the watchlisted person/entity.

How to read the findings:
- MATCH / EXACT = supports the match. MISMATCH = contradicts the match.
- MISSING = unknown. It is NEUTRAL: never use missing data as evidence for FALSE_POSITIVE or TRUE_MATCH.

Decision rules:
- FALSE_POSITIVE: at least one hard identifier CONTRADICTS (birth year differs, nationality differs, ID differs, or party type differs).
- TRUE_MATCH: name similarity >= 90 AND no contradictions AND (same ID number OR same full date of birth + same nationality).
- NEEDS_REVIEW: anything else, e.g. only year of birth matches, or identifiers are missing so nothing confirms or contradicts.
- A similar name alone is never enough for TRUE_MATCH.
- Use ONLY the facts given. Quote them accurately; do not invent facts.

Think step by step: first copy the contradicting and confirming identifiers from the findings, then decide.
Respond with JSON only, fields in this order:
{"contradictions": ["identifiers whose finding is MISMATCH"],
 "confirmations": ["identifiers whose finding is MATCH or EXACT"],
 "decision": "FALSE_POSITIVE" | "TRUE_MATCH" | "NEEDS_REVIEW",
 "confidence": number between 0 and 1,
 "rationale": "2-4 sentences an auditor can follow, citing the evidence",
 "key_factors": ["short factor", "..."]}"""


def _step(name: str, kind: str, summary: str, output: dict, started: float) -> dict:
    return {
        "name": name,
        "kind": kind,
        "summary": summary,
        "output": output,
        "duration_ms": round((time.perf_counter() - started) * 1000),
    }


def _build_prompt(alert: dict, features: dict, risk_score: int) -> str:
    """Compact plain-language facts. Small models reason far better over short labelled facts than raw JSON."""
    cust, wl, ctx = alert["customer"], alert["watchlist"], alert.get("context", {})
    contradictions = _contradictions(features)
    confirmations = [k for k in ("dob", "nationality", "id_number") if features[k]["result"] in ("MATCH", "EXACT")]
    lines = [
        f"List type: {alert['list_type']} - listed because: {wl.get('reason')}",
        f"Customer: {cust['name']} | {cust['type']} | DOB {cust.get('dob') or 'unknown'} | "
        f"nationality {cust.get('nationality') or 'unknown'} | occupation: {cust.get('occupation') or 'unknown'}",
        f"Watchlist: {wl['name']} | {wl['type']} | DOB {wl.get('dob') or 'unknown'} | nationality {wl.get('nationality') or 'unknown'}",
        "",
        "Findings (computed by the matching engine):",
        f"- Name similarity: {features['name_similarity']}/100 (after normalizing spelling variants)",
        f"- Date of birth: {features['dob']['result']} - {features['dob']['detail']}",
        f"- Nationality: {features['nationality']['result']} - {features['nationality']['detail']}",
        f"- ID number: {features['id_number']['result']} - {features['id_number']['detail']}",
        f"- Party type: {features['type']['result']} - {features['type']['detail']}",
        f"- Contradicting identifiers: {', '.join(contradictions) if contradictions else 'NONE'}",
        f"- Confirming identifiers: {', '.join(confirmations) if confirmations else 'NONE'}",
        f"- Strong confirmation (same ID, or same full DOB + nationality): {'YES' if _strong_confirmation(features) else 'NO'}",
        f"- Rules-based risk score: {risk_score}/100",
        "",
        "Context:",
        f"- KYC notes: {ctx.get('kyc_notes') or 'none'}",
        f"- Adverse media: {'; '.join(ctx.get('adverse_media', [])) or 'none'}",
        "- Prior alerts: " + ("; ".join(f"{p['date']} {p['outcome']}: {p['note']}" for p in ctx.get("prior_alerts", [])) or "none"),
        "",
        "Apply the decision rules to these findings.",
    ]
    return "\n".join(lines)


def _contradictions(features: dict) -> list[str]:
    return [k for k in ("dob", "nationality", "id_number", "type") if features[k]["result"] == "MISMATCH"]


def _strong_confirmation(features: dict) -> bool:
    return features["id_number"]["result"] == "MATCH" or (
        features["dob"]["result"] == "EXACT" and features["nationality"]["result"] == "MATCH")


def _consistency_issue(decision: str, features: dict) -> str | None:
    """Verify the model's decision is actually supported by the deterministic evidence."""
    if decision == "FALSE_POSITIVE" and not _contradictions(features):
        return "Model said FALSE_POSITIVE but no identifier contradicts the match"
    if decision == "TRUE_MATCH" and (_contradictions(features) or not _strong_confirmation(features)):
        return "Model said TRUE_MATCH without a strong confirming identifier (or despite a contradiction)"
    return None


def _rules_decision(score: int, features: dict) -> dict:
    """Fallback adjudicator used when no LLM is available or the LLM output is invalid."""
    findings = [features[k]["detail"] for k in ("dob", "nationality", "id_number") if features[k]["result"] != "MISSING"]
    if score < 30:
        decision, conf = "FALSE_POSITIVE", 0.9
    elif score >= 80:
        decision, conf = "TRUE_MATCH", 0.85
    else:
        decision, conf = "NEEDS_REVIEW", 0.5
    rationale = (
        f"Rules-based assessment: name similarity {features['name_similarity']}/100, risk score {score}/100. "
        + ("; ".join(findings) if findings else "Few identifiers available to confirm or exclude the match.")
        + "."
    )
    return {"decision": decision, "confidence": conf, "rationale": rationale, "key_factors": findings[:5]}


def _guardrails(list_type: str, score: int, adjudication: dict, features: dict) -> dict:
    """Compliance policy. Deterministic and always has the final word over the model."""
    decision, conf = adjudication["decision"], adjudication["confidence"]
    reasons = []

    issue = _consistency_issue(decision, features)
    if issue:
        return {"route": "ESCALATE", "requires_human": True,
                "reasons": [f"Evidence check failed: {issue}. Decision not trusted, sent to analyst"]}

    if decision == "TRUE_MATCH":
        if list_type == "SANCTIONS":
            return {"route": "BLOCK_AND_REPORT", "requires_human": True,
                    "reasons": ["Probable sanctions match: freeze funds pending analyst sign-off and regulatory report"]}
        if list_type == "PEP":
            return {"route": "ENHANCED_DUE_DILIGENCE", "requires_human": True,
                    "reasons": ["Confirmed PEP: relationship allowed but requires enhanced due diligence"]}
        return {"route": "ESCALATE", "requires_human": True,
                "reasons": ["Adverse media match: analyst must assess the allegations"]}

    if decision == "NEEDS_REVIEW":
        reasons.append("Model could not reach a confident decision")
    if decision == "FALSE_POSITIVE":
        if conf < AUTO_CLOSE_MIN_CONFIDENCE:
            reasons.append(f"Confidence {conf:.2f} below auto-close threshold {AUTO_CLOSE_MIN_CONFIDENCE}")
        if score > AUTO_CLOSE_MAX_SCORE:
            reasons.append(f"Model says false positive but risk score {score} > {AUTO_CLOSE_MAX_SCORE}: model/rules disagreement")
    if adjudication.get("source") == "rules-fallback" and decision != "FALSE_POSITIVE":
        reasons.append("LLM unavailable or output invalid; rules fallback used")

    if reasons:
        return {"route": "ESCALATE", "requires_human": True, "reasons": reasons}
    return {"route": "AUTO_CLOSE", "requires_human": False,
            "reasons": [f"False positive with confidence {conf:.2f} and low risk score {score}"]}


def run_alert(alert: dict, llm: OllamaClient | None, on_step: Callable[[dict], None] | None = None) -> dict:
    steps: list[dict] = []
    run_started = time.perf_counter()

    def emit(step: dict) -> None:
        steps.append(step)
        if on_step:
            on_step(step)

    cust, wl = alert["customer"], alert["watchlist"]
    is_entity = cust["type"] == "ENTITY" or wl["type"] == "ENTITY"

    # 1. Normalize
    t = time.perf_counter()
    c_tokens = matching.normalize_name(cust["name"], is_entity)
    w_tokens = matching.normalize_name(wl["name"], is_entity)
    emit(_step("Normalize entities", "code",
               f"'{cust['name']}' -> {c_tokens} | '{wl['name']}' -> {w_tokens}",
               {"customer_tokens": c_tokens, "watchlist_tokens": w_tokens}, t))

    # 2. Compare
    t = time.perf_counter()
    features = {
        "name_similarity": matching.name_similarity(c_tokens, w_tokens),
        "dob": matching.compare_dob(cust.get("dob"), wl.get("dob")),
        "nationality": matching.compare_simple(cust.get("nationality"), wl.get("nationality"), "Nationality/jurisdiction"),
        "id_number": matching.compare_simple(cust.get("id_number"), wl.get("id_number"), "ID / registration number"),
        "type": matching.compare_simple(cust.get("type"), wl.get("type"), "Party type"),
    }
    emit(_step("Compare attributes", "code",
               f"Name {features['name_similarity']}/100 · DOB {features['dob']['result']} · "
               f"Nationality {features['nationality']['result']} · ID {features['id_number']['result']}",
               features, t))

    # 3. Context
    t = time.perf_counter()
    ctx = alert.get("context", {})
    emit(_step("Gather context", "lookup",
               f"{len(ctx.get('adverse_media', []))} adverse media hit(s), {len(ctx.get('prior_alerts', []))} prior decision(s)",
               ctx, t))

    # 4. Score
    t = time.perf_counter()
    risk_score, contributions = matching.score(features)
    emit(_step("Risk scoring", "code", f"Risk score {risk_score}/100",
               {"risk_score": risk_score, "contributions": contributions}, t))

    # 5. Adjudicate
    t = time.perf_counter()
    user_prompt = _build_prompt(alert, features, risk_score)
    adjudication, error = None, None
    if llm is not None:
        for _attempt in range(2):  # one retry on invalid output
            try:
                adjudication = validate_decision(llm.chat_json(SYSTEM_PROMPT, user_prompt))
                adjudication["source"] = f"llm:{llm.model}"
                break
            except LLMError as exc:
                error = str(exc)
    if adjudication is None:
        adjudication = _rules_decision(risk_score, features)
        adjudication["source"] = "rules-fallback" if llm is not None else "rules-only"
    if error and adjudication["source"].startswith("rules"):
        adjudication["llm_error"] = error
    adjudication["prompt_sha256"] = hashlib.sha256((SYSTEM_PROMPT + user_prompt).encode()).hexdigest()[:16]
    emit(_step("AI adjudication", "llm" if adjudication["source"].startswith("llm") else "code",
               f"{adjudication['decision']} (confidence {adjudication['confidence']:.2f}) via {adjudication['source']}",
               adjudication, t))

    # 6. Guardrails
    t = time.perf_counter()
    route = _guardrails(alert["list_type"], risk_score, adjudication, features)
    emit(_step("Compliance guardrails", "policy", f"Route: {route['route']}", route, t))

    # 7. Audit
    t = time.perf_counter()
    result = {
        "alert_id": alert["alert_id"],
        "processed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "risk_score": risk_score,
        "decision": adjudication["decision"],
        "confidence": adjudication["confidence"],
        "rationale": adjudication["rationale"],
        "key_factors": adjudication.get("key_factors", []),
        "source": adjudication["source"],
        "route": route["route"],
        "requires_human": route["requires_human"],
        "route_reasons": route["reasons"],
        "total_ms": round((time.perf_counter() - run_started) * 1000),
    }
    emit(_step("Audit record", "code", "Decision trace stored for audit",
               {"record_hash": hashlib.sha256(json.dumps(result, sort_keys=True).encode()).hexdigest()[:16]}, t))
    result["steps"] = steps
    return result
