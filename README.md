# AML Alert Adjudication Agent

A prototype multi-step AI agent that reviews sanctions / PEP / adverse-media **screening alerts**,
auto-closes clear false positives, and escalates everything else to a human analyst with an
auditable, evidence-based rationale.

**Live demo:** https://aml-alert-agent.streamlit.app
(hosted version shows results produced by the local LLM; live runs there use the rules engine)

> Personal prototype built in December 2026 to explore AI-driven AML alert adjudication.
> All customers, watchlist entries and news articles are **synthetic**.

## The problem
Name screening generates large numbers of alerts, and most of them are false positives
("Jan Kowalski" flagged against "Ivan Kovalsky"). Analysts spend a lot of time closing them by hand,
and every decision must be explainable to a regulator.

## Workflow

```
Alert ─► 1. Normalize ─► 2. Compare ─► 3. Context ─► 4. Risk score ─► 5. LLM adjudication ─► 6. Guardrails ─┬─► Auto-close
          (code)          (code)        (lookup)       (code)            (schema-validated)      (policy)       └─► Analyst review
                                                                                                                       │
                                                                     7. Audit log ◄────────────────────────────────────┘
```

| Step | What it does | Why this way |
|---|---|---|
| 1. Normalize | Strip accents/titles, unify transliterations (Mohamed/Muhammad, El/Al) | Most false positives come from spelling variants |
| 2. Compare | Name similarity, DOB, nationality, ID, party type | Deterministic = repeatable and auditable |
| 3. Context | KYC notes, adverse media, prior decisions | What a human analyst would check |
| 4. Risk score | Transparent weighted score with per-factor breakdown | Independent check on the LLM |
| 5. Adjudication | LLM weighs the evidence → decision, confidence, rationale (JSON, schema-checked, 1 retry) | Judgment + plain-English explanation |
| 6. Guardrails | Evidence check rejects model decisions the facts don't support; sanctions matches never auto-actioned; low confidence or model/score disagreement escalates | The model recommends, policy decides |
| 7. Audit | Every step, timing, prompt hash, analyst action logged | Regulator can replay any decision |

## Run it

Windows quick start: double-click `setup.bat` once, then `start_demo.bat`.
Full instructions are in [SETUP_GUIDE.md](SETUP_GUIDE.md).

```powershell
pip install -r requirements.txt

# Optional: local LLM (free, offline, no data leaves the machine)
winget install Ollama.Ollama
ollama pull qwen2.5:3b

streamlit run app.py
```

Without Ollama the app runs in **rules-only mode** and labels every decision as such.

## Project layout
```
app.py              Streamlit UI (queue, investigation, dashboard, audit log)
agent/matching.py   Normalization, similarity, attribute comparison, risk score
agent/llm.py        Ollama client + output schema validation
agent/pipeline.py   The 7-step workflow and compliance guardrails
agent/store.py      Results + append-only audit log (runs/)
data/alerts.json    10 synthetic alerts covering typical edge cases
```

## Next steps
- Evaluation set with labelled outcomes to measure precision/recall of auto-closure
- Swap in a stronger hosted model behind the same interface and compare
- Learn from analyst overrides (feedback loop into thresholds)
