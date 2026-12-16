"""The Streamlit user interface.

Start the backend first:   uv run uvicorn src.api.main:app --port 8000
Then, in a second terminal: uv run streamlit run ui/app.py
"""

import os

import streamlit as st
from api_client import ApiClient, ApiError
from view_helpers import (
    LANGUAGE_LABELS,
    chain_versions,
    default_version,
    filename_for,
    language_label,
    results_table,
    status_style,
    summarize_results,
    version_label,
)

API_URL = os.environ.get("API_URL", "http://127.0.0.1:8000")
LANGUAGE_IDS = list(LANGUAGE_LABELS)
SEVERITY_ICONS = {"critical": "🔴", "major": "🟠", "minor": "🟡"}
EXAMPLES = {
    "Prime checker": "Write a program that reads an integer n and prints Yes if n is prime, otherwise No",
    "Sort numbers": "Read integers on one line and print them sorted in ascending order, separated by single spaces",
    "Word count": "Read a line of text and print how many words it contains",
}
SHORT_JOBS = ("explain", "review")  # answered in one piece, with no live progress

st.set_page_config(page_title="Multi-Agent Code Generator", page_icon="🤖", layout="wide")

STATE_DEFAULTS = {
    "session_id": None,
    "language": "python",
    "detail": None,
    "last_result": None,
    "selected_version_id": None,
    "convert_result": None,
    "tools_result": None,
    "request_text": "",
    "job": None,
}
for _key, _value in STATE_DEFAULTS.items():
    if _key not in st.session_state:
        st.session_state[_key] = _value

# While a job is queued or running, every control is locked, so nothing can interrupt it.
busy = st.session_state.job is not None


@st.cache_resource
def get_client(url: str) -> ApiClient:
    return ApiClient(url)


@st.cache_data(ttl=15, show_spinner=False)
def load_health(url: str):
    return ApiClient(url).health()


client = get_client(API_URL)


# ----------------------------------------------------------------------
# State changes (button callbacks run before the page is drawn)
# ----------------------------------------------------------------------
def flash(level: str, text: str) -> None:
    st.session_state["flash"] = (level, text)


def show_flash() -> None:
    item = st.session_state.get("flash")
    if item:
        del st.session_state["flash"]
        getattr(st, item[0])(item[1])


def reset_main() -> None:
    st.session_state.update(
        session_id=None, detail=None, last_result=None, selected_version_id=None
    )


def new_program() -> None:
    reset_main()
    st.session_state["request_text"] = ""


def use_example(text: str) -> None:
    st.session_state["request_text"] = text


def refresh_detail() -> None:
    session_id = st.session_state.session_id
    if session_id is None:
        st.session_state.detail = None
        return
    try:
        st.session_state.detail = client.get_session(session_id)
    except ApiError as exc:
        st.session_state.detail = None
        flash("error", str(exc))


def open_session(session_id: int) -> None:
    try:
        detail = client.get_session(session_id)
    except ApiError as exc:
        flash("error", str(exc))
        return
    st.session_state.update(
        session_id=session_id,
        language=detail["language"],
        detail=detail,
        selected_version_id=None,
        last_result=None,
    )


def remove_session(session_id: int) -> None:
    try:
        client.delete_session(session_id)
    except ApiError as exc:
        flash("error", str(exc))
        return
    if st.session_state.session_id == session_id:
        reset_main()
    flash("success", "The session was deleted.")


def undo_last() -> None:
    try:
        reply = client.undo(st.session_state.session_id)
    except ApiError as exc:
        flash("error", str(exc))
        return
    st.session_state.last_result = None
    st.session_state.selected_version_id = None
    refresh_detail()
    if reply["undone"]:
        flash("success", "Went back to the previous version.")
    else:
        flash("info", "Nothing to undo: this is the first version.")


# ----------------------------------------------------------------------
# Queueing a job (a button only queues it; the job runs at the end of the page)
# ----------------------------------------------------------------------
def queue_job(label: str, path: str, payload: dict, target: str) -> None:
    st.session_state.job = {"label": label, "path": path, "payload": payload, "target": target}


def submit_generate() -> None:
    request = st.session_state.get("request_text", "").strip()
    if len(request) < 5:
        flash("warning", "Please describe the program you want in a few words.")
        return
    language = st.session_state.get("language_choice", "python")
    queue_job(
        "The agents are working...", "/generate", {"request": request, "language": language}, "generate"
    )


def submit_follow_up() -> None:
    change = st.session_state.get("follow_up_text", "").strip()
    session_id = st.session_state.session_id
    if len(change) < 5:
        flash("warning", "Please describe the change in a few words.")
        return
    queue_job(
        "The agents are applying your change...",
        f"/sessions/{session_id}/follow-up",
        {"change": change},
        "follow_up",
    )


def submit_convert() -> None:
    source = st.session_state.get("convert_source")
    target = st.session_state.get("convert_target")
    code = st.session_state.get("convert_code", "")
    if source == target:
        flash("warning", "Please choose two different languages.")
    elif not code.strip():
        flash("warning", "Please paste some code first.")
    else:
        queue_job(
            "Converting and verifying...",
            "/convert",
            {"code": code, "source_language": source, "target_language": target},
            "convert",
        )


def submit_tool() -> None:
    tool = st.session_state.get("tool_choice", "Explain")
    code = st.session_state.get("tools_code", "")
    if not code.strip():
        flash("warning", "Please paste some code first.")
        return
    payload = {"code": code, "language": st.session_state.get("tools_language", "python")}
    if tool == "Debug":
        payload.update(
            problem=st.session_state.get("tools_problem", ""),
            sample_input=st.session_state.get("tools_sample", ""),
            expected_output=st.session_state.get("tools_expected", ""),
        )
        queue_job("Debugging...", "/debug", payload, "debug")
    else:
        payload["description"] = st.session_state.get("tools_description", "")
        path = "/explain" if tool == "Explain" else "/review"
        queue_job("The agent is reading your code...", path, payload, tool.lower())


def apply_result(target: str, result: dict) -> None:
    """Store the result of a finished job."""
    if target in ("generate", "follow_up"):
        st.session_state.last_result = result
        session_id = result.get("session_id")
        if session_id is not None:
            st.session_state.session_id = session_id
            st.session_state.language = result.get("language") or st.session_state.language
            st.session_state.selected_version_id = result.get("version_id")
            refresh_detail()
    elif target == "convert":
        st.session_state.convert_result = result
    else:
        st.session_state.tools_result = {"tool": target.title(), "data": result}


def run_job(label: str, path: str, payload: dict, streaming: bool) -> tuple[dict | None, str | None]:
    """Run a job on the backend and show what the agents are doing, live."""
    result = None
    failure = None
    with st.status(label, expanded=True) as status:
        status.write("The controls are locked until the agents finish. Please wait.")
        try:
            if streaming:
                result = client.run_stream(
                    path, payload, on_event=lambda text: status.write(f"▸ {text}")
                )
            else:
                result = client.post_json(path, payload)
        except ApiError as exc:
            failure = str(exc)
            status.update(label="The request could not be completed", state="error")
        else:
            status.update(label="Finished", state="complete", expanded=False)
    return result, failure


def execute_pending_job(area) -> None:
    """Run the queued job (if any), store its result, and redraw the page unlocked."""
    job = st.session_state.get("job")
    if not job:
        return
    result = failure = None
    try:
        with area:
            result, failure = run_job(
                job["label"], job["path"], job["payload"], job["target"] not in SHORT_JOBS
            )
    finally:
        st.session_state.job = None  # always unlock, even if the run was stopped
    if failure:
        flash("error", failure)
    elif result is not None:
        apply_result(job["target"], result)
    st.rerun()


# ----------------------------------------------------------------------
# Building blocks
# ----------------------------------------------------------------------
def render_banner(result: dict | None) -> None:
    if not result or busy:
        return
    level, title = status_style(result.get("status"))
    getattr(st, level)(f"**{title}.** {result.get('message', '')}".strip())


def render_review(review: dict) -> None:
    st.write(review.get("summary") or "No summary.")
    issues = review.get("issues") or []
    if not issues:
        st.success("No issues found.")
    for issue in issues:
        icon = SEVERITY_ICONS.get(issue.get("severity"), "⚪")
        st.markdown(
            f"{icon} **{str(issue.get('severity', '')).title()}"
            f" · {issue.get('category', '')}**: {issue.get('description', '')}"
        )
        if issue.get("suggestion"):
            st.caption(f"Suggestion: {issue['suggestion']}")
    st.caption("A review is advice from a small language model. The tests decide whether code works.")


def render_run(
    run: dict, language: str, prefix: str, *, full: bool, tests_note: str | None = None
) -> None:
    """Show one result: code, tests, review, explanation and the agent log."""
    tests = run.get("tests") or []
    sections = ["Code"]
    if full or tests:
        sections.append("Tests")
    if full:
        sections += ["Review", "Explanation"]
    sections.append("Agent log")
    tabs = dict(zip(sections, st.tabs(sections)))

    with tabs["Code"]:
        code = run.get("code") or ""
        if code:
            st.code(code, language=language)
            st.download_button(
                "⬇ Download code", data=code, file_name=filename_for(language),
                key=f"{prefix}_download", disabled=busy,
            )
        else:
            st.info("There is no code for this result.")
        if run.get("debug_attempts"):
            st.caption(f"Debugging attempts used: {run['debug_attempts']}")

    if "Tests" in tabs:
        with tabs["Tests"]:
            st.markdown(f"**{summarize_results(tests)}**")
            if tests:
                st.dataframe(results_table(tests), hide_index=True)
                if tests_note:
                    st.caption(tests_note)
                for test in tests:
                    if not test.get("passed"):
                        with st.expander(f"Why “{test.get('name')}” failed"):
                            st.markdown("**Input**")
                            st.code(test.get("input") or "(empty)", language=None)
                            st.markdown("**Expected output**")
                            st.code(test.get("expected_output") or "(empty)", language=None)
                            st.markdown("**Actual output**")
                            st.code(test.get("actual_output") or "(empty)", language=None)
                            if (test.get("stderr") or "").strip():
                                st.markdown("**Error output**")
                                st.code(test["stderr"], language=None)
            else:
                st.info("No tests were run for this result.")

    if "Review" in tabs:
        with tabs["Review"]:
            if run.get("review"):
                render_review(run["review"])
            else:
                st.info("There is no review for this version.")

    if "Explanation" in tabs:
        with tabs["Explanation"]:
            explanation = run.get("explanation")
            if explanation and explanation.get("markdown"):
                st.markdown(explanation["markdown"])
                st.caption("Complexity is an estimate made by a small language model.")
            else:
                st.info("An explanation is created once all tests pass.")

    with tabs["Agent log"]:
        events = run.get("events") or []
        if events:
            for event in events:
                st.markdown(f"- {event}")
        else:
            st.info("No events were recorded.")


# ----------------------------------------------------------------------
# Tab 1: generate and improve
# ----------------------------------------------------------------------
def new_request_form() -> None:
    st.selectbox(
        "Programming language",
        LANGUAGE_IDS,
        format_func=language_label,
        key="language_choice",
        disabled=busy,
    )
    st.text_area(
        "What should the program do?",
        key="request_text",
        height=130,
        placeholder="Example: Write a program that reads n and prints Yes if n is prime, otherwise No",
        disabled=busy,
    )
    st.caption("Try an example:")
    columns = st.columns(len(EXAMPLES))
    for column, (name, text) in zip(columns, EXAMPLES.items()):
        column.button(
            name, key=f"example_{name}", on_click=use_example, args=(text,), disabled=busy
        )
    st.button(
        "Generate", type="primary", key="generate_button", on_click=submit_generate, disabled=busy
    )


def session_view(detail: dict) -> None:
    versions = detail["versions"]
    st.caption(
        f"**Request:** {detail['base_request'][:200]} · "
        f"**Language:** {language_label(detail['language'])}"
    )
    if not versions:
        st.info("No code was saved for this session.")
        return

    selected = default_version(versions, st.session_state.selected_version_id)
    shown = selected
    if len(versions) > 1:
        by_id = {v["id"]: v for v in versions}
        ids = [v["id"] for v in versions]
        chosen_id = st.selectbox(
            "Version",
            ids,
            index=ids.index(selected["id"]),
            format_func=lambda vid: version_label(by_id[vid]),
            key=f"version_pick_{detail['id']}_{selected['id']}",
            disabled=busy,
        )
        shown = by_id[chosen_id]
    st.caption(f"{version_label(shown)} — {shown.get('message', '')}")
    render_run(shown, shown["language"], f"gen_{shown['id']}", full=True)

    st.divider()
    chain = chain_versions(versions)
    if not chain:
        st.info(
            "There is no working version of this program to change yet. "
            "Start a new program from the sidebar."
        )
        return

    st.subheader("Change the program")
    with st.form("follow_up_form", clear_on_submit=True):
        st.text_input(
            "Describe a change in plain English",
            key="follow_up_text",
            placeholder="Example: If n is negative, print Invalid instead of Yes or No",
            disabled=busy,
        )
        st.form_submit_button(
            "Apply change", type="primary", on_click=submit_follow_up, disabled=busy
        )
    if len(chain) > 1:
        st.button("↩ Undo last change", key="undo_button", on_click=undo_last, disabled=busy)


def generate_tab() -> None:
    render_banner(st.session_state.last_result)
    if st.session_state.session_id is None:
        new_request_form()
        return
    detail = st.session_state.detail
    if detail is None:
        st.info("This session could not be loaded.")
        return
    session_view(detail)


# ----------------------------------------------------------------------
# Tab 2: convert code
# ----------------------------------------------------------------------
def convert_tab() -> None:
    left, right = st.columns(2)
    source = left.selectbox(
        "From", LANGUAGE_IDS, format_func=language_label, key="convert_source", disabled=busy
    )
    right.selectbox(
        "To", LANGUAGE_IDS, index=1, format_func=language_label, key="convert_target", disabled=busy
    )
    st.text_area("Paste the program to convert", height=260, key="convert_code", disabled=busy)
    st.caption(
        "The program must read standard input and print to standard output. "
        "The converted version is verified by running both programs on the same inputs."
    )
    st.button(
        "Convert and verify",
        type="primary",
        key="convert_button",
        on_click=submit_convert,
        disabled=busy,
    )

    result = st.session_state.convert_result
    if result:
        render_banner(result)
        if result.get("code"):
            render_run(
                result,
                result.get("language") or st.session_state.get("convert_target", "javascript"),
                "convert",
                full=False,
                tests_note="In a conversion, “Expected” is what the original program printed.",
            )


# ----------------------------------------------------------------------
# Tab 3: tools for pasted code
# ----------------------------------------------------------------------
def tools_tab() -> None:
    tool = st.radio(
        "What do you want to do?",
        ["Explain", "Review", "Debug"],
        horizontal=True,
        key="tool_choice",
        disabled=busy,
    )
    language = st.selectbox(
        "Language", LANGUAGE_IDS, format_func=language_label, key="tools_language", disabled=busy
    )
    st.text_area("Paste your code", height=260, key="tools_code", disabled=busy)

    if tool == "Debug":
        st.text_input("What goes wrong? (optional)", key="tools_problem", disabled=busy)
        left, right = st.columns(2)
        left.text_area("Example input (optional)", height=100, key="tools_sample", disabled=busy)
        right.text_area(
            "Expected output for that input (optional)",
            height=100,
            key="tools_expected",
            disabled=busy,
        )
        st.caption(
            "With an example input and expected output, the fix must print exactly that. "
            "Without them, the fix is only checked for crashes."
        )
    else:
        st.text_input(
            "What is the program supposed to do? (optional)", key="tools_description", disabled=busy
        )

    st.button(tool, type="primary", key="tools_button", on_click=submit_tool, disabled=busy)

    stored = st.session_state.tools_result
    if not stored or busy:
        return
    st.divider()
    st.subheader(f"Result: {stored['tool']}")
    data = stored["data"]
    if stored["tool"] == "Debug":
        render_banner(data)
        if data.get("code"):
            render_run(data, data.get("language") or language, "debug", full=False)
    elif data.get("status") != "ok":
        render_banner(data)
    elif stored["tool"] == "Explain":
        st.markdown(data["explanation"]["markdown"])
        st.caption("Complexity is an estimate made by a small language model.")
    else:
        render_review(data["review"])


# ----------------------------------------------------------------------
# Page layout
# ----------------------------------------------------------------------
def load_history() -> list[dict]:
    try:
        return client.list_sessions(limit=15)
    except ApiError:
        return []


health = load_health(API_URL)

with st.sidebar:
    st.title("🤖 Code Agents")
    st.button("➕ New program", key="new_program", on_click=new_program, disabled=busy)
    st.divider()
    st.subheader("History")
    sessions = load_history()
    if not sessions:
        st.caption("No saved sessions yet.")
    for item in sessions:
        name_col, delete_col = st.columns([5, 1])
        title = (item["title"] or "Untitled")[:28]
        name_col.button(
            f"{title} · {item['version_count']}",
            key=f"open_{item['id']}",
            on_click=open_session,
            args=(item["id"],),
            disabled=busy,
        )
        delete_col.button(
            "🗑",
            key=f"delete_{item['id']}",
            on_click=remove_session,
            args=(item["id"],),
            help="Delete this session",
            disabled=busy,
        )
    st.divider()
    st.subheader("Status")
    if health is None:
        st.error("Backend offline")
    else:
        st.caption(f"Model: {health['llm_model']}")
        st.markdown(("✅" if health["llm_ok"] else "❌") + " Language model (Ollama)")
        st.markdown(("✅" if health["sandbox_ok"] else "❌") + " Code sandbox (Docker)")
    if st.button("Refresh status", key="refresh_status", disabled=busy):
        load_health.clear()
        st.rerun()

st.title("Multi-Agent Code Generator")
st.caption(
    "Describe a program in plain English. A team of AI agents writes it, tests it in a "
    "secure Docker sandbox, fixes it, and explains it."
)
show_flash()

if health is None:
    st.session_state.job = None  # nothing can run while the backend is offline
    st.error(f"Cannot reach the backend at {API_URL}.")
    st.markdown("Start it in another terminal, then press **Refresh status** in the sidebar:")
    st.code("uv run uvicorn src.api.main:app --port 8000", language="bash")
    st.stop()
if not health["llm_ok"]:
    st.warning(health["llm_message"] or "The language model is not available.")
if not health["sandbox_ok"]:
    st.warning(health["sandbox_message"] or "The code sandbox is not available.")

progress_area = st.container()  # the live progress of a running job appears here, at the top

tab_generate, tab_convert, tab_tools = st.tabs(
    ["💬 Generate & improve", "🔁 Convert code", "🛠 Tools for your code"]
)
with tab_generate:
    generate_tab()
with tab_convert:
    convert_tab()
with tab_tools:
    tools_tab()

execute_pending_job(progress_area)  # last: the page is fully drawn (and locked) before this runs