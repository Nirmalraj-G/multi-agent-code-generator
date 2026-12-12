from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from src.db import crud
from src.db.database import init_db, make_engine
from src.db.models import CaseResult, ChatSession, CodeVersion
from src.features.converter import ConversionPipeline
from src.features.follow_up import CodingSession

DB_FILE = Path("demo.db")
DB_FILE.unlink(missing_ok=True)  # start fresh every time

engine = make_engine(f"sqlite:///{DB_FILE.as_posix()}")
init_db(engine)
factory = sessionmaker(bind=engine, expire_on_commit=False)

REQUEST = "Write a program that reads an integer n and prints Even if n is even, otherwise Odd"
CHANGE = "If n is negative, print Negative instead of Even or Odd"


def show(title: str) -> None:
    print(f"\n{'=' * 12} {title} {'=' * 12}")


def say(text: str) -> None:
    print(">>", text)


def count_rows(db) -> dict:
    return {
        "sessions": db.scalar(select(func.count()).select_from(ChatSession)),
        "code_versions": db.scalar(select(func.count()).select_from(CodeVersion)),
        "test_results": db.scalar(select(func.count()).select_from(CaseResult)),
    }


coding = CodingSession()
with factory() as db:
    session_id = crud.create_session(db, REQUEST, "python").id

show("1. New program")
state = coding.start(REQUEST, "python", on_event=say)
with factory() as db:
    crud.record_state(db, session_id, state, kind="generate", request=REQUEST, language="python")

show("2. Follow-up change")
state = coding.follow_up(CHANGE, on_event=say)
with factory() as db:
    crud.record_state(db, session_id, state, kind="follow_up", request=CHANGE, language="python")

show("3. Convert the current program to JavaScript")
original = coding.current.code if coding.current else ""
conversion = ConversionPipeline().convert("python", "javascript", original, on_event=say)
with factory() as db:
    crud.record_conversion(db, session_id, conversion, input_code=original)

show("4. History read back from the database")
with factory() as db:
    chat = crud.get_session(db, session_id)
    print(f"Session {chat.id}: {chat.title!r} ({chat.language})")
    for v in crud.list_versions(db, session_id):
        passed = sum(t.passed for t in v.test_results)
        print(
            f"\nversion {v.number} | kind={v.kind} | language={v.language} | "
            f"status={v.status} | tests={passed}/{len(v.test_results)} | "
            f"debug attempts={v.debug_attempts}"
        )
        print(f"request: {v.request[:90]}")
        print(v.code)

show("5. Simulated restart: rebuild the conversation from the database")
with factory() as db:
    chat = crud.get_session(db, session_id)
    restored = CodingSession()
    restored.restore(chat.base_request, chat.language, crud.restorable_versions(db, session_id))
print("Restored current version:", restored.current.number if restored.current else None)
print("Restored changes:", restored.changes)

show("6. Undo is stored too")
with factory() as db:
    print("Undo done:", crud.undo_latest(db, session_id))
    chat = crud.get_session(db, session_id)
    after_undo = CodingSession()
    after_undo.restore(chat.base_request, chat.language, crud.restorable_versions(db, session_id))
    print("Current version after undo and restart:", after_undo.current.number)
    print("Rows in each table:", count_rows(db))

engine.dispose()
print(f"\nThe database file is {DB_FILE.resolve()}")