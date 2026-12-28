"""Shared desktop navigation, page headings and compact tables."""
from html import escape

import streamlit as st

WORKSPACE_PAGES = ("Schedule", "Datesheet", "Materials & hours", "Topics", "Calendar sync")


def navigate(page, schedule_mode=None):
    state = st.session_state
    if page != state.page:
        state.view_revision += 1
    state.page = page
    if page == "Schedule":
        state.schedule_mode = schedule_mode or "default"


def select_workspace(key, page="Schedule", schedule_mode=None):
    st.session_state.workspace = key
    st.session_state.view_revision += 1
    navigate(page, schedule_mode)


def nav_button(label, page, schedule_mode=None, *, key, primary=False, disabled=False):
    return st.button(label, key=key, type="primary" if primary else "secondary",
                     disabled=disabled, on_click=navigate, args=(page, schedule_mode))


def sidebar():
    with st.sidebar:
        st.html('<div class="pp-brand"><span>P</span>PrepPilot</div>')
        for heading, pages in (("Workspace", WORKSPACE_PAGES), ("Tools", ("Practice", "Evaluation"))):
            st.html(f'<p class="pp-nav-label">{heading}</p>')
            for page in pages:
                active = "active" if page == st.session_state.page else "idle"
                with st.container(key=f"menu_{active}_{page}"):
                    st.button(page, key=f"nav_{page}", on_click=navigate, args=(page,),
                              type="tertiary", width="stretch")


def heading(page, title, subtitle, choices):
    name, workspace = st.columns([4, 1.5], vertical_alignment="center")
    name.html(f'<div class="pp-eyebrow">{escape(page)}</div>')
    labels = {"new": "New setup"} | choices
    selected = "new" if st.session_state.workspace is None else st.session_state.workspace
    if st.session_state.get("workspace_pick") != selected:
        st.session_state.workspace_pick = selected

    def switch():
        selected_key = st.session_state.workspace_pick
        st.session_state.workspace = None if selected_key == "new" else selected_key
        st.session_state.view_revision += 1
        st.session_state.schedule_mode = "default"

    workspace.selectbox("Workspace", list(labels), format_func=labels.__getitem__,
                        key="workspace_pick", on_change=switch, label_visibility="collapsed")
    st.title(title, anchor=False)
    st.caption(subtitle)


def badge(message, tone="grey"):
    st.html(f'<span class="pp-badge pp-{tone}">{escape(str(message))}</span>')


def table(headers, rows, *, empty="Nothing to show yet."):
    """Render a short read-only table with wrapping and accessible headings."""
    heads = "".join(f'<th scope="col">{escape(str(h))}</th>' for h in headers)
    cells = "".join(
        "<tr>" + "".join(f"<td>{escape(str(v))}</td>" for v in row) + "</tr>" for row in rows
    )
    if not cells:
        cells = f'<tr><td class="pp-empty" colspan="{len(headers)}">{escape(empty)}</td></tr>'
    st.html(f'<div class="pp-table"><table><thead><tr>{heads}</tr></thead><tbody>{cells}</tbody></table></div>')


def describe_error(error):
    if hasattr(error, "errors"):
        return " / ".join(item["msg"] for item in error.errors(include_input=False))
    return str(error)
