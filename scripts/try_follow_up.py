from src.features.follow_up import CodingSession
from src.sandbox.executor import run_code


def show_events(text: str) -> None:
    print(">>", text)


def independent_check(session: CodingSession, cases: list[tuple[str, str]]) -> None:
    print("Independent check (my own inputs, not the LLM's tests):")
    for stdin, expected in cases:
        res = run_code(session.language, session.current.code, stdin=stdin + "\n")
        got = res.stdout.strip()
        mark = "OK " if got == expected else "BAD"
        print(f"  [{mark}] input={stdin!r} expected={expected!r} got={got!r}")


def show_stage(title: str, state, session: CodingSession, cases) -> None:
    print(f"\n{'=' * 12} {title} {'=' * 12}")
    print("STATUS :", state.get("status"))
    print("MESSAGE:", state.get("message"))
    if session.current:
        print(f"Saved versions: {len(session.versions)} (current = version {session.current.number})")
        print("\n--- current code ---")
        print(session.current.code)
        independent_check(session, cases)


session = CodingSession()

state = session.start(
    "Write a program that reads an integer n and prints Even if n is even, otherwise Odd",
    "python",
    on_event=show_events,
)
show_stage(
    "VERSION 1: original program",
    state,
    session,
    [("4", "Even"), ("7", "Odd"), ("-3", "Odd"), ("0", "Even")],
)

state = session.follow_up(
    "If n is negative, print Negative instead of Even or Odd", on_event=show_events
)
show_stage(
    "VERSION 2: negative numbers",
    state,
    session,
    [("4", "Even"), ("7", "Odd"), ("-3", "Negative"), ("-4", "Negative"), ("0", "Even")],
)

state = session.follow_up("If n is zero, print Zero", on_event=show_events)
show_stage(
    "VERSION 3: zero",
    state,
    session,
    [("4", "Even"), ("7", "Odd"), ("-3", "Negative"), ("-4", "Negative"), ("0", "Zero")],
)

print(f"\n{'=' * 12} UNDO the last change {'=' * 12}")
restored = session.undo()
print(f"Back to version {restored.number}")
independent_check(session, [("4", "Even"), ("7", "Odd"), ("-3", "Negative"), ("-4", "Negative"), ("0", "Even")],)

print(f"\n{'=' * 12} Follow-up with no program yet {'=' * 12}")
empty = CodingSession().follow_up("make it faster please")
print("STATUS :", empty["status"])
print("MESSAGE:", empty["message"])