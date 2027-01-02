"""Shared desktop navigation, page headings and compact tables."""
from base64 import b64encode
from html import escape
from pathlib import Path

import streamlit as st

BRAND_ICON = Path(__file__).with_name("brand.svg")
BRAND_SRC = "data:image/svg+xml;base64," + b64encode(BRAND_ICON.read_bytes()).decode("ascii")

WORKSPACE_PAGES = (
    ("Schedule", "schedule"),
    ("Courses", "materials"),
    ("Datesheet", "datesheet"),
    ("Study Hours", "hours"),
)
TOOL_PAGES = (
    ("Topics Priority", "topics"),
    ("Schedule History", "history"),
    ("Practice", "practice"),
    ("Evaluation", "evaluation"),
)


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
    st.html(Path(__file__).with_name("sidebar.css"))
    with st.sidebar, st.container(key="sidebar_navigation"):
        st.html(f'<div class="pp-brand"><img src="{BRAND_SRC}" alt=""><span>PrepPilot</span></div>')
        with st.container(key="sidebar_pages"):
            sidebar_buttons(WORKSPACE_PAGES)
        with st.container(key="sidebar_tools"):
            st.html('<h2 class="pp-nav-label">Tools</h2>')
            sidebar_buttons(TOOL_PAGES)


def sidebar_buttons(pages):
    for label, icon in pages:
        with st.container(key=f"sidebar_icon_{icon}"):
            st.button(label, key=f"nav_{label}", on_click=navigate, args=(label,),
                      type="primary" if label == st.session_state.page else "secondary", width="stretch")


def heading(page, title, subtitle):
    st.html(f'<div class="pp-eyebrow">{escape(page)}</div>')
    st.title(title, anchor=False)
    st.caption(subtitle)


MARK_TODAY = "Mark today's sessions as Studied or Not studied first."


def workspace_feedback():
    if notice := st.session_state.pop("workspace_notice", None):
        if notice == MARK_TODAY:
            st.html(f'<div class="pp-checkin-toast" role="status">{escape(notice)}</div>')
        else:
            st.success(notice)
    if error := st.session_state.pop("workspace_error", None):
        st.error(error)


def badge(message, tone="grey"):
    st.html(f'<span class="pp-badge pp-{tone}">{escape(str(message))}</span>')


def file_preview_text(text, messages=()):
    with st.container(height=240, border=True, key="file_preview_text"):
        for message in messages:
            if message:
                st.caption(message)
        if text:
            st.html(f'<pre class="pp-preview">{escape(text)}</pre>')
        elif not any(messages):
            st.caption("No readable text.")


def file_preview_actions(key, approve, reject, *, readable):
    with st.container(horizontal=True, horizontal_alignment="right", gap="small"):
        if st.button("Reject", key=f"{key}_reject"):
            reject()
        if st.button("Approve", key=f"{key}_approve", type="primary", disabled=not readable,
                     help="Send the previewed text to Gemini for extraction."):
            approve()


def panel_empty(illustration, title, description):
    st.html(f"""
        <div class="pp-panel-empty">
          <div class="pp-panel-art {escape(illustration)}" aria-hidden="true"></div>
          <h3>{escape(title)}</h3>
          <p>{escape(description)}</p>
        </div>
    """)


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
