"""Simple file-based persistence: latest results per alert + append-only audit log."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "alerts.json"
RUNS = ROOT / "runs"
RESULTS = RUNS / "results.json"
AUDIT = RUNS / "audit.jsonl"
# Results produced earlier by the local LLM (qwen2.5:3b). Shown until the agent is run again,
# and restored on reset, so a hosted demo always has real model output to show.
SEED_RESULTS = ROOT / "data" / "seed_results.json"
SEED_AUDIT = ROOT / "data" / "seed_audit.jsonl"


def load_alerts() -> list[dict]:
    return json.loads(DATA.read_text(encoding="utf-8"))


def load_results() -> dict:
    for path in (RESULTS, SEED_RESULTS):
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
    return {}


def save_result(result: dict) -> None:
    RUNS.mkdir(exist_ok=True)
    results = load_results()
    previous = results.get(result["alert_id"], {})
    result["analyst"] = None  # a new agent run resets any earlier analyst review
    results[result["alert_id"]] = result
    RESULTS.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    audit("agent", result["alert_id"], {
        "route": result["route"], "decision": result["decision"], "confidence": result["confidence"],
        "source": result["source"], "risk_score": result["risk_score"],
        "replaced_previous": bool(previous),
    })


def save_analyst_review(alert_id: str, action: str, final_route: str, comment: str) -> None:
    results = load_results()
    if alert_id not in results:
        return
    results[alert_id]["analyst"] = {
        "action": action, "final_route": final_route, "comment": comment,
        "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    RESULTS.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    audit("analyst", alert_id, {"action": action, "final_route": final_route, "comment": comment})


def audit(actor: str, alert_id: str, details: dict) -> None:
    RUNS.mkdir(exist_ok=True)
    if not AUDIT.exists() and SEED_AUDIT.exists():  # keep the seeded history when the log starts
        AUDIT.write_text(SEED_AUDIT.read_text(encoding="utf-8"), encoding="utf-8")
    entry = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "actor": actor, "alert_id": alert_id, **details}
    with AUDIT.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def load_audit() -> list[dict]:
    path = AUDIT if AUDIT.exists() else SEED_AUDIT
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def reset() -> None:
    for p in (RESULTS, AUDIT):
        if p.exists():
            p.unlink()
