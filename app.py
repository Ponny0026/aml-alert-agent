"""AML Alert Adjudication Agent - Streamlit UI.

Run:  streamlit run app.py
"""
from __future__ import annotations

import json

import streamlit as st

from agent import store
from agent.llm import OllamaClient
from agent.pipeline import run_alert

st.set_page_config(page_title="AML Alert Adjudication Agent", page_icon="🛡️", layout="wide")

# Status colours: icon + label always accompany the colour, never colour alone.
ROUTES = {
    "AUTO_CLOSE": ("✅", "Auto-closed: false positive", "#0aac23", "#ffffff"),
    "ESCALATE": ("⚠️", "Escalated to analyst", "#fbb315", "#0b0b0b"),
    "ENHANCED_DUE_DILIGENCE": ("🔍", "Enhanced due diligence", "#f18a59", "#ffffff"),
    "BLOCK_AND_REPORT": ("⛔", "Block & report", "#dc3c3d", "#ffffff"),
}
KIND_ICON = {"code": "⚙️", "lookup": "🗂️", "llm": "🧠", "policy": "🛡️"}


def badge(route: str) -> str:
    icon, label, bg, fg = ROUTES[route]
    return (f"<span style='background:{bg};color:{fg};padding:4px 12px;border-radius:12px;"
            f"font-weight:600;font-size:0.95rem'>{icon} {label}</span>")


def route_text(route: str | None) -> str:
    if not route:
        return "—"
    icon, label, *_ = ROUTES[route]
    return f"{icon} {label}"


alerts = store.load_alerts()
alerts_by_id = {a["alert_id"]: a for a in alerts}
results = store.load_results()

# ---------------- Sidebar ----------------
with st.sidebar:
    st.header("🛡️ Agent settings")
    ollama_up, _ = OllamaClient().status()
    mode = st.radio("Adjudication engine", ["Local LLM (Ollama)", "Rules only (no LLM)"],
                    index=0 if ollama_up else 1)
    llm = None
    if mode.startswith("Local"):
        model = st.text_input("Model", value="qwen2.5:3b")
        llm = OllamaClient(model=model)
        ready, msg = llm.status()
        (st.success if ready else st.error)(msg)
        if not ready:
            st.caption("Without a running model the agent falls back to rules and escalates anything it can't close.")
    elif not ollama_up:
        st.info("No local LLM on this server (hosted demo). Saved results were produced by **qwen2.5:3b** "
                "running locally; live runs here use the rules engine and are labelled *rules-only*.")

    st.divider()
    if st.button("▶ Run agent on all alerts", type="primary", width="stretch"):
        bar = st.progress(0.0, text="Starting…")
        for i, a in enumerate(alerts):
            bar.progress(i / len(alerts), text=f"Processing {a['alert_id']}…")
            store.save_result(run_alert(a, llm))
        bar.progress(1.0, text="Done")
        st.rerun()
    if st.button("Reset to saved results", width="stretch"):
        store.reset()
        st.rerun()
    st.divider()
    st.caption("All customers, watchlists and articles are **synthetic demo data**. No real persons.")

st.title("🛡️ AML Alert Adjudication Agent")
st.caption("A multi-step AI agent that reviews sanctions / PEP / adverse-media screening alerts, "
           "auto-closes clear false positives and escalates everything else to a human analyst with an auditable rationale.")

tab_queue, tab_inv, tab_dash, tab_audit, tab_how = st.tabs(
    ["📥 Alert queue", "🔎 Investigate", "📊 Dashboard", "🧾 Audit log", "🏗️ How it works"])

# ---------------- Queue ----------------
with tab_queue:
    rows = []
    for a in alerts:
        r = results.get(a["alert_id"])
        analyst = (r or {}).get("analyst")
        rows.append({
            "Alert": a["alert_id"],
            "List": a["list_type"],
            "Customer": a["customer"]["name"],
            "Watchlist hit": a["watchlist"]["name"],
            "Risk score": r["risk_score"] if r else None,
            "AI decision": r["decision"] if r else "Not processed",
            "Confidence": r["confidence"] if r else None,
            "Route": route_text(r["route"]) if r else "—",
            "Analyst": (f"{analyst['action']} → {route_text(analyst['final_route'])}" if analyst
                        else ("Pending review" if r and r["requires_human"] else "—")),
        })
    st.dataframe(rows, hide_index=True, width="stretch",
                 column_config={
                     "Risk score": st.column_config.ProgressColumn("Risk score", min_value=0, max_value=100, format="%d"),
                     "Confidence": st.column_config.NumberColumn("Confidence", format="%.2f"),
                 })
    st.caption(f"{len(results)} of {len(alerts)} alerts processed. Open an alert in the **Investigate** tab.")

# ---------------- Investigate ----------------
with tab_inv:
    alert_id = st.selectbox(
        "Alert", list(alerts_by_id),
        format_func=lambda i: f"{i} · {alerts_by_id[i]['customer']['name']} ↔ {alerts_by_id[i]['watchlist']['name']} ({alerts_by_id[i]['list_type']})")
    alert = alerts_by_id[alert_id]
    cust, wl = alert["customer"], alert["watchlist"]

    left, right = st.columns([3, 2])
    with left:
        st.subheader("Customer vs. watchlist hit")
        st.dataframe([
            {"Field": "Name", "Customer": cust["name"], "Watchlist hit": wl["name"]},
            {"Field": "Type", "Customer": cust["type"], "Watchlist hit": wl["type"]},
            {"Field": "Date of birth", "Customer": cust.get("dob") or "—", "Watchlist hit": wl.get("dob") or "—"},
            {"Field": "Nationality", "Customer": cust.get("nationality") or "—", "Watchlist hit": wl.get("nationality") or "—"},
            {"Field": "ID / reg. no.", "Customer": cust.get("id_number") or "—", "Watchlist hit": wl.get("id_number") or "—"},
            {"Field": "Occupation / listing reason", "Customer": cust.get("occupation") or "—", "Watchlist hit": wl.get("reason") or "—"},
        ], hide_index=True, width="stretch")
        st.caption(f"List: {wl.get('list_name')}  ·  KYC: {alert['context'].get('kyc_notes', '')}")
    with right:
        st.subheader("Run the agent")
        st.write("Executes the 7-step workflow live on this alert.")
        if st.button("▶ Run agent on this alert", type="primary"):
            with st.status("Agent working…", expanded=True) as status:
                def on_step(s: dict) -> None:
                    status.write(f"{KIND_ICON[s['kind']]} **{s['name']}** — {s['summary']}  `{s['duration_ms']} ms`")
                result = run_alert(alert, llm, on_step)
                status.update(label=f"Done in {result['total_ms'] / 1000:.1f}s", state="complete")
            store.save_result(result)
            st.rerun()

    r = results.get(alert_id)
    if r:
        st.divider()
        c1, c2, c3, c4 = st.columns([2, 1, 1, 1])
        c1.markdown(badge(r["route"]), unsafe_allow_html=True)
        c2.metric("AI decision", r["decision"].replace("_", " ").title())
        c3.metric("Confidence", f"{r['confidence']:.0%}")
        c4.metric("Risk score", f"{r['risk_score']}/100")

        st.markdown("**Rationale**")
        st.info(r["rationale"])
        if r["key_factors"]:
            st.markdown("**Key factors:** " + " · ".join(r["key_factors"]))
        st.markdown("**Why this route:** " + "; ".join(r["route_reasons"]))
        st.caption(f"Engine: {r['source']} · processed {r['processed_at']} · {r['total_ms']} ms")

        st.markdown("#### Agent trace")
        for i, s in enumerate(r["steps"], 1):
            with st.expander(f"{i}. {KIND_ICON[s['kind']]} {s['name']} — {s['summary']}"):
                st.json(s["output"])

        st.markdown("#### Analyst review (human-in-the-loop)")
        if r.get("analyst"):
            a = r["analyst"]
            st.success(f"{a['action']} → {route_text(a['final_route'])} · “{a['comment'] or 'no comment'}” · {a['at']}")
        with st.form(f"review-{alert_id}"):
            action = st.radio("Action", ["Approve", "Override"], horizontal=True)
            override = st.selectbox("Override route to", list(ROUTES), format_func=route_text)
            comment = st.text_input("Comment (stored in audit log)")
            if st.form_submit_button("Submit review"):
                final = r["route"] if action == "Approve" else override
                store.save_analyst_review(alert_id, action, final, comment)
                st.rerun()
    else:
        st.info("Not processed yet. Click **Run agent on this alert**.")

# ---------------- Dashboard ----------------
with tab_dash:
    done = list(results.values())
    if not done:
        st.info("Run the agent first (sidebar → **Run agent on all alerts**).")
    else:
        n = len(done)
        auto = sum(r["route"] == "AUTO_CLOSE" for r in done)
        human = n - auto
        avg_s = sum(r["total_ms"] for r in done) / n / 1000
        reviewed = [r for r in done if r.get("analyst")]
        agree = sum(r["analyst"]["action"] == "Approve" for r in reviewed)

        minutes = st.slider("Assumed manual review time per alert (minutes)", 5, 60, 15,
                            help="Assumption for the estimate below; replace with the client's real handling time.")
        m1, m2, m3, m4, m5 = st.columns(5)
        m1.metric("Alerts processed", f"{n}/{len(alerts)}")
        m2.metric("Auto-closed", f"{auto} ({auto / n:.0%})")
        m3.metric("Sent to analyst", human)
        m4.metric("Avg agent time", f"{avg_s:.1f}s")
        m5.metric("Est. analyst time saved", f"{auto * minutes} min", help="Auto-closed alerts × assumed minutes per manual review")
        st.metric("Analyst agreement with agent",
                  f"{agree}/{len(reviewed)} ({agree / len(reviewed):.0%})" if reviewed else "No reviews yet")

        st.markdown("#### Outcomes by route")
        st.dataframe([{"Route": route_text(k), "Alerts": sum(r["route"] == k for r in done)} for k in ROUTES],
                     hide_index=True, width="stretch")

# ---------------- Audit ----------------
with tab_audit:
    log = store.load_audit()
    if log:
        st.dataframe(list(reversed(log)), hide_index=True, width="stretch")
        st.download_button("Download audit log (JSONL)", "\n".join(json.dumps(e, ensure_ascii=False) for e in log),
                           file_name="audit.jsonl")
    else:
        st.info("No audit events yet.")

# ---------------- How it works ----------------
with tab_how:
    st.graphviz_chart("""
digraph {
  rankdir=LR; node [shape=box style="rounded,filled" fillcolor="#f4f4f4" fontname="Helvetica"];
  A [label="Screening alert"];
  N [label="1. Normalize\\n(code)"]; C [label="2. Compare attributes\\n(code)"];
  X [label="3. Gather context\\n(KYC, media, history)"]; S [label="4. Risk score\\n(code)"];
  L [label="5. AI adjudication\\n(LLM + schema check)" fillcolor="#e8eefc"];
  G [label="6. Compliance guardrails\\n(policy, final say)" fillcolor="#fff4d6"];
  H [label="Analyst review\\n(human-in-the-loop)"]; Z [label="Auto-close"];
  U [label="7. Audit log"];
  A -> N -> C -> X -> S -> L -> G; G -> Z [label="confident FP"]; G -> H [label="everything else"];
  Z -> U; H -> U;
}""")
    st.markdown("""
**Design decisions**
- **Code for matching, LLM for judgment.** Name/DOB/ID comparison is deterministic so it is repeatable and auditable.
  The LLM only weighs evidence that code already extracted, and must cite it.
- **Guardrails always win.** The model can recommend; compliance policy decides. A sanctions match is never auto-actioned,
  low confidence or model-vs-score disagreement is always escalated.
- **Verify the model's reasoning.** The model must list contradicting and confirming identifiers before deciding,
  and an evidence check rejects any decision the facts don't support (e.g. "true match" on a birth year alone).
- **Fail safe, not fail open.** Invalid model output is retried once, then replaced by a rules fallback that escalates
  anything it cannot clearly close.
- **Local model.** Runs on Ollama so no customer data leaves the machine, which matters in a bank.
- **Every step is traced** (inputs, outputs, timings, prompt hash) so an auditor can replay why an alert was closed.
""")
