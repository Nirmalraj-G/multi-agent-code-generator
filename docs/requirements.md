# Requirements and where they are met

Source: the project brief "Intelligent Multi-Agent Natural Language to Multi-Programming Language Code Generation, Testing and Optimization System".

## Functional requirements

| ID | Requirement | Implemented in | Checked by |
|---|---|---|---|
| F1 | Accept programming requests in natural language | `RequirementAnalyzer`, `POST /generate`, UI tab "Generate & improve" | `test_validators.py`, `test_api.py`; scenarios G1, R1 to R4 |
| F2 | Select a target language (Python, Java, C, C++, JavaScript) | `sandbox/languages.py`, language selector, `GET /languages` | `test_sandbox.py` (every language); G1 to G3 |
| F3 | Generate code for the instructions and language | `CodeGenerator` with per-language rules | `test_workflow.py`; G1 to G3 |
| F4 | Convert code between languages | `features/converter.py`, `conversion_hints.py`, `POST /convert` | `test_converter.py`, `test_conversion_hints.py`; C1 to C4 |
| F5 | Explain code in understandable steps | `ExplanationAgent`, `POST /explain` | `test_debug_and_explain.py`, `test_code_tools.py`; T1 |
| F6 | Review code for logic, syntax, readability and quality | `CodeReviewer`, `POST /review` | `test_testing_agent.py`, `test_code_tools.py`; T2 |
| F7 | Generate test cases and test inputs | `TestingAgent.generate`, `InputDesigner` (conversion) | `test_testing_agent.py`, `test_converter.py`; G1 |
| F8 | Execute code in an isolated sandbox and show outputs and errors | `sandbox/executor.py` | `test_sandbox.py`, `test_sandbox_errors.py`; R5, R6 |
| F9 | Debug and improve code from test failures | `DebuggingAgent`, the loop in `workflow/graph.py`, `ExpectationChecker`, best-version rollback | `test_debug_and_explain.py`, `test_workflow.py`, `test_arbitration.py`; G4, G5 |
| F10 | Optimization suggestions and time and space complexity | `ExplanationAgent` (estimates, labelled as such) | `test_debug_and_explain.py`; T1 |
| F11 | Iterative modification through follow-up instructions | `features/follow_up.py`, follow-up and undo endpoints | `test_follow_up.py`, `test_api.py`; F1, F2 |

## Agentic workflow

| Agent | Role | File |
|---|---|---|
| Requirement Analyzer | Task, constraints, input and output, clarifying question or refusal | `agents/requirement_analyzer.py` |
| Code Generation | Code in the chosen language, or a modification of earlier code | `agents/code_generator.py` |
| Code Review | Quality, logic and potential issues (advice) | `agents/code_reviewer.py` |
| Testing | Test cases from the specification, run in the sandbox | `agents/testing_agent.py` |
| Debugging | Revises the code from test results and errors | `agents/debugging_agent.py` |
| Explanation | Explains the solution and complexity | `agents/explanation_agent.py` |
| Expectation Checker (added) | Works out the correct output independently, to tell a wrong test from wrong code | `agents/expectation_checker.py` |

The agents are connected by a LangGraph state graph (`workflow/graph.py`), shown in [workflow_diagram.md](workflow_diagram.md).

## Technical requirements

| ID | Requirement | Solution |
|---|---|---|
| TR1 | Python | Python 3.12 |
| TR2 | LLM through Ollama or an API | Ollama, model `qwen2.5-coder:7b` |
| TR3 | LangGraph or equivalent | LangGraph |
| TR4 | Streamlit or similar UI | Streamlit |
| TR5 | FastAPI or similar backend | FastAPI, with streaming progress |
| TR6 | Isolated, restricted execution | Docker container per run (see architecture.md) |
| TR7 | Database for sessions, code history and test results | SQLite through SQLAlchemy (tables `sessions`, `code_versions`, `test_results`) |

## Constraints

| ID | Constraint | How it is met |
|---|---|---|
| K1 | More than one programming language | Five languages, all tested in the sandbox |
| K2 | No direct execution on the host | Every run is in a container; a pre-flight check refuses to continue when Docker is unavailable |
| K3 | Handle invalid, incomplete or ambiguous requests | Analyzer statuses (`needs_clarification`, `invalid`), fixed request filter, clear error statuses |
| K4 | Demonstrate several tasks and test scenarios | [test_scenarios.md](test_scenarios.md) |

## Deliverables

| Deliverable | Where |
|---|---|
| Working application with a user-friendly interface | `ui/`, `src/api/` |
| Natural language to code in several languages | `/generate` |
| Conversion, explanation, review and debugging | `/convert`, `/explain`, `/review`, `/debug` |
| Test generation and secure execution | `agents/testing_agent.py`, `sandbox/` |
| Agent and workflow source code | `src/agents/`, `src/workflow/` |
| Documentation, architecture, workflow diagram | `README.md`, `docs/` |
| Demonstration | [test_scenarios.md](test_scenarios.md) and the demo video |