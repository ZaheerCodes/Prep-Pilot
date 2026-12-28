"""Daily study availability and date-specific overrides."""
from dataclasses import dataclass
from datetime import date, timedelta

import streamlit as st

from preppilot.ui.layout import describe_error


@dataclass
class HoursEditor:
    hours: float | None
    overrides: dict[int, tuple[date, float]]
    next_row: int

    def add_override(self, start):
        used = {day for day, _ in self.overrides.values()}
        day = next(start + timedelta(days=offset) for offset in range(len(used) + 1)
                   if start + timedelta(days=offset) not in used)
        self.overrides[self.next_row] = (day, 0.0)
        self.next_row += 1


def study_hours_view(plans, key, work, approved, revision, draft, *, recorded=False):
    start = max(draft.day, date.today()) if approved and not recorded else draft.day
    prefix = f"study_hours:{key}:{approved.id if approved else 0}:{revision}"
    editors = st.session_state.setdefault("availability_editors", {})
    if key not in editors or editors[key][0] != prefix:
        hours, overrides = draft.saved_availability or (None, {})
        editors[key] = prefix, HoursEditor(hours, dict(enumerate(sorted(overrides.items()))), len(overrides))
    editor = editors[key][1]

    with st.container(border=True, key="panel_availability"):
        st.subheader("Daily availability", anchor=False)
        editor.hours = st.number_input("Usual hours per day", min_value=0.0, max_value=24.0,
                                       value=editor.hours, step=.5, key=f"{prefix}:hours", disabled=recorded)
        st.caption("Set different hours for a specific date. Enter 0 for a day off.")
        for index, (day, hours) in list(editor.overrides.items()):
            if day < start:
                continue
            when, length, remove = st.columns([1.4, 1, .4], vertical_alignment="bottom")
            day = when.date_input("Study date", day, min_value=start, key=f"{prefix}:day:{index}",
                                  disabled=recorded)
            hours = length.number_input("Hours", 0.0, 24.0, hours, step=.5, key=f"{prefix}:amount:{index}",
                                        disabled=recorded)
            editor.overrides[index] = day, hours
            if not recorded:
                remove.button("Remove", icon=":material/close:", key=f"{prefix}:remove:{index}",
                              help=f"Remove override for {day:%d %b %Y}", on_click=editor.overrides.pop,
                              args=(index,))
        if recorded:
            return
        with st.container(horizontal=True, horizontal_alignment="distribute"):
            st.button("Add override", icon=":material/add:", key=f"{prefix}:add", on_click=editor.add_override,
                      args=(start,))
            save = st.button("Save availability", type="primary", key="save_availability")
        if save:
            days = dict(editor.overrides.values())
            if editor.hours is None:
                st.error("Enter your usual study hours.")
            elif len(days) != len(editor.overrides):
                st.error("Choose each override date only once.")
            else:
                try:
                    if work and (editor.hours, days) != (work.usual_hours, work.overrides):
                        updated = work.model_copy(update={"usual_hours": editor.hours, "overrides": days})
                        plans.save_inputs(key, approved.id if approved else None, revision, updated)
                except ValueError as error:
                    st.error(describe_error(error))
                else:
                    draft.saved_availability = editor.hours, days
                    st.session_state.workspace_notice = "Study hours saved."
                    st.rerun()
