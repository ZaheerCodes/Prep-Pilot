"""Research runs and exports in a dedicated workspace."""
import json

import streamlit as st

from preppilot.evaluation.cases import ROOT, cases
from preppilot.evaluation.experiment import CONFIGS, PROTOCOL
from preppilot.evaluation.results import batches, export_csv, load_batch, run_batch, summary


def evaluation(store):
    catalog = cases()
    with st.container(border=True, key="panel_evaluation_setup"):
        st.subheader("Run setup")
        left, right = st.columns(2)
        names = left.multiselect("Cases", list(catalog), default=["S01"],
                                 format_func=lambda key: f"{key} / {catalog[key].description}")
        configs = right.multiselect("Configurations", list(CONFIGS), default=list(CONFIGS))
        repeats = left.number_input("Repeats per case", min_value=1, step=1, value=1)
        judge = right.checkbox("Separate Gemini judge (1 to 5)", value=True)
        selected = [catalog[name] for name in names]
        count = len(selected) * len(configs) * repeats
        note, action = st.columns([4, 1.45], vertical_alignment="center")
        note.caption(f"Protocol {PROTOCOL}. Live runs use Gemini quota. The judge receives the reference.")
        if action.button(f"Run {count} {'attempt' if count == 1 else 'attempts'}", key="run_tests",
                         type="primary", disabled=not count):
            progress = st.progress(0)

            def update(i, total, label):
                progress.progress(i / total, text=f"{i + 1} of {total} / {label}")

            try:
                batch = run_batch(store, selected, configs, repeats, judge, update)
            except Exception:
                st.error("The batch stopped early. Completed attempts are still available in Results.")
            else:
                st.session_state.selected_batch = batch
                st.success(f"Saved {count} attempts.")
            progress.empty()

    available = batches(store)
    recorded = ROOT / "examples/evaluation-pilot.json"
    if recorded.is_file():
        available["pilot"] = "Recorded S01 pilot / offline"
    with st.container(border=True, key="panel_evaluation_results"):
        st.subheader("Results")
        batch_select, csv_output, json_output = st.columns([4.1, 1.15, 1.4], vertical_alignment="bottom")
        batch = batch_select.selectbox("Batch", list(available), format_func=available.get,
                                       key="selected_batch", disabled=not available)
        rows = (
            json.loads(recorded.read_text(encoding="utf8")) if batch == "pilot" else
            (load_batch(store, batch) if batch else [])
        )
        csv_output.download_button("Export CSV", export_csv(rows), f"evaluation-{batch}.csv",
                                   "text/csv", disabled=not rows)
        json_output.download_button("Export JSON", json.dumps(rows, indent=2),
                                    f"evaluation-{batch}.json", "application/json", disabled=not rows)
        show_cases = len({row["case"] for row in rows}) > 1 or any(row["repeat"] > 1 for row in rows)
        results = [{
            "Configuration": f"{row['config']} / {CONFIGS.get(row['config'], '')}",
            **({"Case": row["case"], "Repeat": row["repeat"]} if show_cases else {}),
            "Code check": ("Error" if row["status"] == "error" else "Passed" if row["success"] else "Failed"),
            "Issues": row["violations"],
            "Seconds": round(row["latency_ms"] / 1000, 2) if row["latency_ms"] is not None else None,
            "Tokens": row["tokens"],
            "Judge": f"{row['score']}/5" if row.get("score") is not None else None,
        } for row in rows]
        if results:
            st.dataframe(results, hide_index=True, width="stretch")
        else:
            st.caption("No attempts saved for this batch.")
        if batch == "pilot":
            st.caption("Recorded pilot on one synthetic case. Review the individual attempts before comparing setups.")
        else:
            st.caption("Success means a valid plan or correct input rejection. Unavailable judge scores are excluded.")
    with st.expander("Inspect attempt"):
        if not rows:
            st.caption("Run a batch to inspect individual results.")
        else:
            item = st.selectbox("Attempt", range(len(rows)), key=f"attempt:{batch}",
                                format_func=lambda i: f"{rows[i]['case']} / {rows[i]['config']} / "
                                                      f"repeat {rows[i]['repeat']}")
            if rows[item].get("judge_reason"):
                st.text(rows[item]["judge_reason"])
            st.json(rows[item], expanded=False)
    if rows:
        with st.expander("Batch summary"):
            st.dataframe(summary(rows), hide_index=True)
