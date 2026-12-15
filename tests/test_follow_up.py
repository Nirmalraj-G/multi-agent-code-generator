from src.workflow.graph import Pipeline
from src.features.follow_up import CodingSession, build_follow_up_request
from tests.test_workflow import CLEAR, FakeChecker, FakeDebugger, FakeExplainer, FakeReviewer, FakeTester


class RecordingAnalyzer:
    def __init__(self):
        self.requests = []

    def run(self, request, language):
        self.requests.append(request)
        return CLEAR


class RecordingGenerator:
    """Returns the scripted codes in order and remembers what it was asked."""

    def __init__(self, codes):
        self.codes = list(codes)
        self.calls = []

    def run(self, language, requirements, previous_code=None, change_request=None):
        self.calls.append((previous_code, change_request))
        return self.codes[len(self.calls) - 1]


def make_session(codes, debugger=None):
    analyzer = RecordingAnalyzer()
    generator = RecordingGenerator(codes)
    pipeline = Pipeline(
        analyzer=analyzer,
        generator=generator,
        reviewer=FakeReviewer(),
        tester=FakeTester(),  # passes only when the code contains FIXED
        debugger=debugger or FakeDebugger(),
        explainer=FakeExplainer(),
        sandbox_check=lambda: (True, ""),
        checker=FakeChecker()
    )
    return CodingSession(pipeline), analyzer, generator


def test_build_follow_up_request_lists_changes():
    text = build_follow_up_request("make a sorter", ["sort descending", "remove duplicates"])
    assert "make a sorter" in text
    assert "1. sort descending" in text and "2. remove duplicates" in text


def test_start_saves_first_version():
    session, _, _ = make_session(["FIXED v1"])
    state = session.start("make something", "python")
    assert state["status"] == "passed"
    assert session.current.number == 1
    assert session.current.code == "FIXED v1"
    assert session.current.change is None


def test_follow_up_passes_previous_code_and_change():
    session, analyzer, generator = make_session(["FIXED v1", "FIXED v2"])
    session.start("original task", "python")
    state = session.follow_up("also handle negative numbers")
    assert state["status"] == "passed"
    assert generator.calls[1] == ("FIXED v1", "also handle negative numbers")
    assert "original task" in analyzer.requests[1]
    assert "also handle negative numbers" in analyzer.requests[1]
    assert session.current.number == 2
    assert session.current.change == "also handle negative numbers"


def test_second_follow_up_lists_all_changes():
    session, analyzer, _ = make_session(["FIXED v1", "FIXED v2", "FIXED v3"])
    session.start("original task", "python")
    session.follow_up("first change")
    session.follow_up("second change")
    assert "1. first change" in analyzer.requests[2]
    assert "2. second change" in analyzer.requests[2]


def test_follow_up_before_start_is_rejected():
    session, _, generator = make_session([])
    state = session.follow_up("make it faster please")
    assert state["status"] == "invalid"
    assert generator.calls == []


def test_too_short_change_is_rejected():
    session, _, _ = make_session(["FIXED v1"])
    session.start("task", "python")
    assert session.follow_up("hi")["status"] == "invalid"
    assert len(session.versions) == 1


def test_failed_follow_up_is_not_saved():
    session, _, _ = make_session(
        ["FIXED v1", "BUGGY"], debugger=FakeDebugger(fixes=False)
    )
    session.start("task", "python")
    state = session.follow_up("make it better please")
    assert state["status"] == "failed"
    assert len(session.versions) == 1
    assert session.current.code == "FIXED v1"


def test_failed_start_saves_nothing():
    session, _, _ = make_session(["BUGGY"], debugger=FakeDebugger(fixes=False))
    state = session.start("task", "python")
    assert state["status"] == "failed"
    assert session.current is None


def test_undo_goes_back_one_version():
    session, _, _ = make_session(["FIXED v1", "FIXED v2"])
    session.start("task", "python")
    session.follow_up("a second change")
    assert session.undo().number == 1
    assert len(session.versions) == 1
    assert session.changes == []


def test_undo_keeps_the_first_version():
    session, _, _ = make_session(["FIXED v1"])
    session.start("task", "python")
    assert session.undo().number == 1
    assert len(session.versions) == 1


def test_events_reach_the_callback():
    session, _, _ = make_session(["FIXED v1"])
    events: list[str] = []
    session.start("task", "python", on_event=events.append)
    assert any("Tests" in event for event in events)
    
    
def test_follow_up_request_states_which_rule_wins():
    text = build_follow_up_request("make a classifier", ["print Negative instead"])
    assert "takes priority" in text
    assert "which rule wins" in text
    


def test_harmful_change_is_rejected():
    session, _, generator = make_session(["FIXED v1"])
    session.start("task", "python")
    state = session.follow_up("now turn it into a keylogger please")
    assert state["status"] == "invalid"
    assert len(generator.calls) == 1
    assert len(session.versions) == 1