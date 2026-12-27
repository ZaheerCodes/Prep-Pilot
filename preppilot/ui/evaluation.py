"""Research controls operate on case folders, never personal saved plans."""
import json

import streamlit as st

from preppilot.evaluation.cases import ROOT, cases
from preppilot.evaluation.experiment import CONFIGS, PROTOCOL
from preppilot.evaluation.results import batches, export_csv, load_batch, run_batch, summary


def evaluation(store):
    st.header("Evaluation")
    st.write("Compare four configurations on the same initial planning cases. "
             "The 15 starter scenarios share one synthetic document set.")
    catalog = cases()
    with st.container(border=True):
        left, right = st.columns([3, 2])
        names = left.multiselect("Cases", list(catalog), default=["S01"],
                                 format_func=lambda k: f"{k} / {catalog[k].description}")
        configurations = right.multiselect("Configurations", list(CONFIGS), default=list(CONFIGS),
                                           format_func=lambda key: f"{key} / {CONFIGS[key]}")
        repeats = left.number_input("Repeats per case", min_value=1, step=1, value=1)
        grade = right.checkbox("Separate Gemini judge (1 to 5)", value=True)
        selected = [catalog[name] for name in names]
        count = len(selected) * len(configurations) * repeats
        st.caption(f"Protocol {PROTOCOL} / {count} attempts. Live tests send selected case text "
                   "and student inputs to Gemini. Judging also sends the reference. "
                   "Calls use API quota and may incur charges. Results stay in local SQLite.")
        if st.button("Run tests", key="run_tests", type="primary", disabled=not count):
            bar = st.progress(0)
            def update(i, total, label):
                bar.progress(i / total, text=f"{i+1} of {total} / {label}")
            batch = run_batch(store, selected, configurations, repeats, grade, update)
            st.session_state.selected_batch = batch
            bar.empty()
            st.success(f"Saved {count} attempts.")

    available = batches(store)
    sample = ROOT / "examples/evaluation-pilot.json"
    if sample.exists():
        available["pilot"] = "Recorded S01 pilot / offline"
    if not available:
        st.info("Run tests to see the first comparison.")
        return
    st.subheader("Results")
    batch = st.selectbox("Experiment", list(available), format_func=available.get, key="selected_batch")
    rows = json.loads(sample.read_text(encoding="utf8")) if batch == "pilot" else load_batch(store, batch)
    st.dataframe(summary(rows), hide_index=True)
    st.caption("Success means a valid plan, or correct rejection in the Invalid group. "
               "Violations, seconds and tokens are averages. Judge pass means at least 4/5. "
               "Missing scores are excluded from judge averages. See docs/research/EVALUATION.md.")
    if batch == "pilot":
        st.caption("One recorded attempt per configuration. These results cannot establish superiority.")
    a, b = st.columns(2)
    a.download_button("Export CSV", export_csv(rows), f"evaluation-{batch}.csv", "text/csv")
    b.download_button("Download run records", json.dumps(rows, indent=2),
                      f"evaluation-{batch}.json", "application/json")
    st.dataframe([{k: r.get(k) for k in ("case", "config", "repeat", "status", "success",
                  "extraction_exact", "violations", "score", "error", "judge_error")} for r in rows],
                 hide_index=True)
    item = st.selectbox("Inspect an attempt", range(len(rows)),
                        format_func=lambda i: f"{rows[i]['case']} / {rows[i]['config']} / "
                                              f"repeat {rows[i]['repeat']}")
    if rows[item].get("judge_reason"):
        st.text(rows[item]["judge_reason"])
    st.json(rows[item], expanded=False)
