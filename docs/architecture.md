# Architecture

## Components

```mermaid
flowchart LR
    UI["Streamlit UI (ui/)"] -->|"HTTP, progress as JSON lines"| API["FastAPI backend (src/api/)"]
    API --> WF["LangGraph workflow (src/workflow/)"]
    API --> CONV["Conversion pipeline (src/features/converter.py)"]
    API --> TOOLS["Tools: explain, review, debug (src/features/code_tools.py)"]
    API --> DB[("SQLite through SQLAlchemy (src/db/)")]
    WF --> AG["Agents (src/agents/)"]
    CONV --> AG
    TOOLS --> AG
    AG --> LLM["Ollama: qwen2.5-coder:7b (src/llm/client.py)"]
    WF --> SB["Docker sandbox (src/sandbox/)"]
    CONV --> SB
    TOOLS --> SB
```

- **UI:** no agent logic at all. It only calls the API and shows the answers. Long jobs stream their progress, and the controls are locked while a job runs.
- **API:** validates requests, runs jobs (two at a time at most, to protect the GPU and Docker), stores results, and turns results into responses. It keeps no conversation in memory: every follow-up rebuilds the session from the database.
- **Workflow:** a LangGraph state graph. Nodes are small functions around the agents, and the decisions (continue, debug, give up) are small pure functions that are tested on their own.
- **Agents:** each agent has one prompt file (`src/llm/prompts/*.txt`), asks the model for JSON where structure matters, and checks the answer with Pydantic (with retries).
- **Sandbox:** the only place where code runs.

## Agent workflow

The full graph is generated from the code: see [workflow_diagram.md](workflow_diagram.md). In short:

1. **analyze:** the Requirement Analyzer returns `clear`, `needs_clarification` or `invalid`. Cheap checks (empty, no letters, too long, harmful) run first, with no model call.
2. **check_sandbox:** a quick pre-flight check. If Docker is unavailable, the run stops before anything is generated.
3. **write_tests:** test cases (standard input and expected output) are written **from the specification**, not from the code.
4. **generate:** the Code Generator writes the program (or changes the previous one for a follow-up).
5. **review:** the Code Reviewer reports issues. This is advice only.
6. **run_tests:** all tests run in the sandbox. The program with the most passing tests is remembered.
7. If tests fail: **check_tests** asks the Expectation Checker to derive the correct output for up to three failing tests, without seeing the expected or actual output. If it agrees with the program and not the test, the test is corrected. Then **debug**: the Debugging Agent receives the exact failures and revises the code, and the tests run again. If a fix makes things worse, the best version is restored. After `MAX_DEBUG_RETRIES` attempts the run ends as `failed` with the best version.
8. **explain:** the Explanation Agent explains the solution, with estimated complexity and optimization ideas.

Outcomes use one vocabulary: `passed`, `failed`, `unverified`, `needs_clarification`, `invalid`, `error` (conversion: `verified`; debug tool: `fixed`, `no_problem`). The UI shows a different banner for each.

## Sandbox

Each run starts a new container from one image (Python 3.12, Node.js 18, JDK 17, gcc and g++) and removes it afterwards.

| Control | Setting | Stops |
|---|---|---|
| Network | `--network none` | data theft, downloads |
| Memory | `--memory 256m`, no swap | memory bombs |
| CPU | `--cpus 1` | CPU hogging |
| Processes | `--pids-limit 128` | fork bombs |
| File system | `--read-only`, 64 MB scratch area (`/tmp`) | tampering, filling the disk |
| Privileges | `--cap-drop ALL`, `no-new-privileges`, non-root user | privilege escalation |
| Input code | mounted read-only | changing the program's own file |
| Time | `timeout` (10 s; 30 s for compiling), host-side backstop | endless loops |
| Files | `ulimit -f` (1 MiB per file) | large files |
| Output | cut inside the container (20 KB), 10,000 characters kept | output floods |
| Leftovers | all processes are killed when the program ends | children that keep a run open |

Docker failures (stopped, paused, image missing) are recognised and reported as sandbox problems, never as a fault in the user's code.

## Data model

```mermaid
erDiagram
    SESSIONS ||--o{ CODE_VERSIONS : contains
    CODE_VERSIONS ||--o{ TEST_RESULTS : has
    SESSIONS {
        int id PK
        string title
        string language
        text base_request
        datetime created_at
        datetime updated_at
    }
    CODE_VERSIONS {
        int id PK
        int session_id FK
        int number
        string kind
        text request
        string language
        text code
        string status
        text message
        bool is_active
    }
    TEST_RESULTS {
        int id PK
        int version_id FK
        string name
        text input_text
        text expected_output
        text actual_output
        bool passed
    }
```

Every run that produces code is stored, including failures, as `generate`, `follow_up`, `convert` or `debug`. Only passing `generate` and `follow_up` versions rebuild a conversation, so a failed edit never replaces working code. Undo sets `is_active` to false, and the history keeps the row.

## Design decisions (and the evidence behind them)

1. **Tests decide, reviews advise.** The reviewer gave a false alarm on correct code and missed a real bug in the same run. Only execution results decide.
2. **Tests come from the specification, not the code.** Tests written from the code would copy its mistakes.
3. **A failing test can be the wrong one.** A model-written test once misled the debugger into breaking correct code. The Expectation Checker works out the answer independently, and a test is corrected only when the checker agrees with the program and not the test.
4. **Never end worse than you started.** The best version is remembered and restored after a fix that makes things worse.
5. **Conversions are verified by running both programs.** The original program's real output is the reference. A first version "verified" on inputs that hid a difference, so fixed trap inputs (empty line, negative numbers, mixed signs, extra spaces) are always added.
6. **Follow-ups need a stated rule priority.** A change like "print Negative instead" left `-4` printing `Even`. The specification must say which rule wins, and tests must cover inputs where rules overlap.
7. **Fail fast and cheaply.** The request filter and the sandbox pre-flight run before any model call.
8. **Honest statuses.** A result that is not proven says so (`unverified`, `failed`), and the best version is still shown.
9. **Everything is injectable.** Agents, the sandbox check and the database are passed in, so the automated tests use fakes and run in seconds.

## Known limitations

See the README. The most important: a 7B model is not fully reliable, conversion proof covers only the tested inputs, and number-type differences (Python float against JavaScript number) are not reliably handled.