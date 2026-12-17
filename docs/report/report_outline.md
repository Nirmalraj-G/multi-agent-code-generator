# Report outline

Aim for 25 to 35 pages. Use the headings below. Evidence (a table, a diagram, a screenshot) is listed for every chapter.

## Front matter
Title page, abstract (150 words: the problem, the approach, the main results and limits), table of contents.

## 1. Introduction
The problem (basic code-generation chatbots are unreliable), the objectives, the scope (five languages, single-file programs that use standard input and output), and a one-paragraph summary of the solution.

## 2. Requirements analysis
Evidence: the tables from `docs/requirements.md`. Explain how the brief became numbered requirements, which were "must", and which parts were risky (sandbox safety, several languages, an agent workflow rather than a chatbot, graceful failures).

## 3. System design
Evidence: the component diagram, the workflow diagram (export `docs/workflow_diagram.md` as a PNG with https://mermaid.live), the data model diagram.
- Architecture and technology choices (why Ollama, LangGraph, FastAPI, Streamlit, SQLite).
- Each agent: purpose, input, output.
- The sandbox design and the table of controls.
- The shared state and conditional edges, including the retry limit.

## 4. Implementation
- Structured model output validated by Pydantic, with retries.
- Prompts kept in files.
- The conversion pipeline: reference output from the original program, trap inputs, language hints.
- Follow-up sessions, versions and undo.
- The streaming API and the UI that locks while agents run.
- Injected dependencies and fake agents for testing.

## 5. Testing and evaluation
Evidence: `docs/test_scenarios.md`, screenshots, the test count and per-file counts, the sandbox attack table, the speed measurements.
Map the results to the evaluation criteria of the brief:

| Criterion | Where to show it |
|---|---|
| Accuracy and relevance of generated code | G1 to G3, test pass rates |
| Support for several languages | G1 to G3, C1 to C4, the sandbox tests |
| Effectiveness of review, testing and debugging | G4, G5, T2 to T4, the finding that reviews miss bugs and tests catch them |
| Agent workflow design | Chapter 3, the workflow diagram |
| Reliability and safety of execution | R5, R6, the sandbox table |
| Usability, response time, failed or ambiguous requests | R1 to R7, the CPU against GPU measurement |
| Code quality, documentation, demonstration | Chapter 4, the README, the video |

## 6. Problems found and how they were solved
This is the strongest chapter. Every row is a real finding from the project.

| Finding | How it showed up | Fix |
|---|---|---|
| The reviewer is unreliable | False alarm on correct code, missed a real bug | Tests decide, reviews advise |
| A weak test suite missed a bug | The buggy prime checker passed (input `1` never tried) | Mandatory boundary inputs, no duplicate inputs |
| Stopped Docker looked like broken code | The debugger "fixed" correct code | Sandbox pre-flight check and error detection |
| A wrong model-written test misled the debugger | A fix broke correct code to satisfy the test | Expectation Checker and best-version rollback |
| A follow-up created overlapping rules | `-4` printed `Even` after "negative" was added | The specification states which rule wins; overlap tests |
| A conversion was "verified" without testing the trap | Inputs never mixed signs | Fixed trap inputs, language hint table |
| The model aborted with a repetition error | A conversion run died | One retry with higher temperature, token cap, fallback inputs |
| A fork bomb held a run open for 25 s | Leftover processes kept the output pipe open | Output to files, all leftovers killed, 1 s result |
| Endless output could flood the host | A known gap from the first sandbox | Output cut inside the container, 1 MiB file limit |
| Ollama silently used the CPU | 7 tokens/s; a damaged CUDA folder | Diagnosis by log and benchmark; reinstall; 39 tokens/s |
| Clicks interrupted a running job | Results never appeared | Jobs are queued, the page is drawn locked, then the job runs |
| A float printed as `4.0` in Python and `4` in JavaScript | The conversion ended "Not solved" | Detected and reported honestly; documented limitation |

## 7. Limitations and future work
Limits: the small model, conversion proof only on tested inputs, number-type differences, a pattern-based request filter, one user, single-file programs, no authentication.
Future work: a larger or fine-tuned model, rule-based conversion fixes for known differences, multi-file projects, PostgreSQL and user accounts, a static analysis step, running tests in parallel containers.

## 8. Conclusion
What was built, what the evidence shows, and what was learned: verification by execution matters more than model confidence.

## Appendices
Setup guide (from the README), the API table, the prompt files, screenshots, the full test list.