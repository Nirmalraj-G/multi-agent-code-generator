# Multi-Agent Code Generator

Turn plain-English requests into **tested, reviewed code** in five programming languages: Python, JavaScript, Java, C and C++. A team of AI agents writes the tests from the specification, generates the code, reviews it, runs it in a locked-down **Docker sandbox**, fixes failures and explains the result. The same system converts code between languages (and proves the conversion by running both programs), explains, reviews and debugs code you paste in, and changes a program through follow-up instructions.

Everything runs on your own computer: a local language model (Ollama), a local database (SQLite) and a local sandbox (Docker).

## Features

| Feature | What it does |
|---|---|
| Generate | Natural language to code, with automatic tests, review, debugging and explanation |
| Follow-up changes | "Now handle negative numbers": each change is tested again, with version history and undo |
| Convert | Converts code to another language and verifies it by running both programs on the same inputs |
| Explain | Step-by-step explanation, estimated time and space complexity, optimization ideas |
| Review | Logic, syntax, readability and quality findings (advice only) |
| Debug | Fixes pasted code that crashes or prints the wrong output, then runs the fix to check it |
| History | Sessions, code versions and test results are stored in SQLite |
| Safety | Code only runs in a container with no network and limited memory, CPU, time and output |

## How it works

```mermaid
flowchart TD
    A["User request"] --> B["Requirement Analyzer"]
    B -->|"vague, invalid or harmful"| X["Ask a question or refuse"]
    B --> C{"Sandbox ready?"}
    C -->|"no"| Y["Clear error, nothing is generated"]
    C -->|"yes"| D["Testing Agent: tests from the specification"]
    D --> E["Code Generator"]
    E --> F["Code Reviewer: advice only"]
    F --> G["Run the tests in the Docker sandbox"]
    G -->|"all pass"| H["Explanation Agent"]
    G -->|"failures"| I["Expectation Checker: is the TEST wrong?"]
    I --> J["Debugging Agent"]
    J --> G
    G -->|"retries used up"| K["Best version and an honest report"]
```

The agents: Requirement Analyzer, Testing Agent, Code Generator, Code Reviewer, Debugging Agent and Explanation Agent, plus an Expectation Checker that tells a wrong test from wrong code. **The tests decide whether code works. Reviews only advise.** More detail is in [docs/architecture.md](docs/architecture.md).

## Requirements

- Python 3.11 or newer (developed on 3.12) and [uv](https://docs.astral.sh/uv/)
- [Docker Desktop](https://www.docker.com/products/docker-desktop/) (running, not paused)
- [Ollama](https://ollama.com) with the model `qwen2.5-coder:7b`
- An NVIDIA GPU with 6 GB or more is strongly recommended. Measured on an RTX 4050: about 39 tokens/s on the GPU against about 7 tokens/s on the CPU.

## Setup

```powershell
git clone https://github.com/Nirmalraj-G/multi-agent-code-generator.git
cd multi-agent-code-generator
uv sync
Copy-Item .env.example .env          # macOS or Linux: cp .env.example .env
docker build -t code-sandbox:latest -f src/sandbox/docker/Dockerfile.multi src/sandbox/docker
ollama pull qwen2.5-coder:7b
```

The Docker build downloads about 1 GB and takes 5 to 10 minutes the first time.

## Run

Start Ollama and Docker Desktop, then use two terminals:

```powershell
# terminal 1: the backend
uv run uvicorn src.api.main:app --port 8000

# terminal 2: the user interface
uv run streamlit run ui/app.py
```

Open http://localhost:8501. The interactive API documentation is at http://127.0.0.1:8000/docs.

## Using the app

- **Generate & improve:** choose a language, describe the program, press **Generate**. Watch the agents work. Then change the program in plain English, or press **Undo**.
- **Convert code:** paste a program, choose the two languages, press **Convert and verify**.
- **Tools for your code:** **Explain**, **Review** or **Debug** code you paste in.
- The sidebar shows the status of the model and the sandbox, and your saved sessions.

Programs must read standard input and print to standard output, in a single file, using only the standard library.

## API

| Endpoint | Purpose |
|---|---|
| `GET /health`, `GET /languages` | Status of the model and sandbox, supported languages |
| `POST /generate` | New program (full agent workflow) |
| `POST /sessions/{id}/follow-up`, `POST /sessions/{id}/undo` | Change the program, go back one version |
| `GET /sessions`, `GET /sessions/{id}`, `DELETE /sessions/{id}` | History |
| `POST /convert` | Convert and verify |
| `POST /explain`, `POST /review`, `POST /debug` | Tools for pasted code |

`generate`, `follow-up`, `convert` and `debug` accept `?stream=true` and then send one JSON line per progress event, followed by the result.

## Configuration

Settings come from `.env` (see `.env.example`).

| Setting | Default | Meaning |
|---|---|---|
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Where Ollama listens |
| `MODEL_NAME` | `qwen2.5-coder:7b` | The language model |
| `KEEP_ALIVE` | `30m` | How long Ollama keeps the model loaded |
| `SANDBOX_TIMEOUT_SECONDS` | `10` | Time limit for one program run |
| `SANDBOX_MEMORY_LIMIT` | `256m` | Memory limit of the sandbox container |
| `MAX_DEBUG_RETRIES` | `3` | Fix attempts before giving up |
| `DATABASE_URL` | `sqlite:///./app.db` | Database (PostgreSQL URLs should work through SQLAlchemy, but are untested) |

`LLM_PROVIDER` exists in the settings, but only Ollama is implemented.

## Tests

```powershell
uv run pytest -q
```

The suite uses fake agents and an in-memory database for speed. The tests that run code in Docker are skipped automatically when Docker is not available. Extra demo scripts are in `scripts/`. See [docs/test_scenarios.md](docs/test_scenarios.md).

## Safety

Generated and pasted code is never run on the host. Each run uses a new container with: no network, 256 MB of memory, 1 CPU, at most 128 processes, a read-only file system with a small scratch area, no Linux capabilities, a non-root user, a time limit, a 1 MiB limit per written file, and output cut inside the container. A fixed filter also refuses requests that clearly ask for harmful software. Details are in [docs/architecture.md](docs/architecture.md).

## Project structure

```text
src/agents/      the agents (analyzer, generator, reviewer, tester, debugger, explainer, expectation checker)
src/workflow/    shared state, the LangGraph workflow, test arbitration
src/llm/         Ollama client and the prompt templates (prompts/*.txt)
src/sandbox/     Docker executor, per-language commands, Dockerfile
src/features/    conversion, follow-up sessions, tools for pasted code
src/api/         FastAPI backend
src/db/          SQLAlchemy models and queries
src/utils/       logging, parsing of model output, request validation
ui/              Streamlit app
tests/           automated tests
scripts/         demo and diagnostic scripts
docs/            architecture, requirements, test scenarios, report outline
```

## Known limitations

- A small local model makes mistakes. Reviews and complexity are estimates, and the tests it writes can be wrong. The system reduces this (tests come from the specification, failing tests are double-checked, the best version is kept) but cannot remove it.
- A conversion is verified only on the inputs that were tried. Differences in number types can still defeat it: for example, a Python float that prints `4.0` becomes `4` in JavaScript, and a 7B model could not fix this reliably. The system reports such cases as "Not solved" instead of claiming success. A conversion counts as "verified" only when at least 4 inputs could be compared; with fewer it is reported as "unverified".
- The harmful-request filter is pattern-based. The sandbox is the main protection.
- Single user, no login. Speed depends heavily on the GPU.