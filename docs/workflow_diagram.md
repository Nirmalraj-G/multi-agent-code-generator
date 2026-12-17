# Agent workflow

```mermaid
---
config:
  flowchart:
    curve: linear
---
graph TD;
	__start__([<p>__start__</p>]):::first
	analyze(analyze)
	check_sandbox(check_sandbox)
	write_tests(write_tests)
	generate(generate)
	review(review)
	run_tests(run_tests)
	debug(debug)
	check_tests(check_tests)
	explain(explain)
	finish_failed(finish_failed)
	__end__([<p>__end__</p>]):::last
	__start__ --> analyze;
	analyze -. &nbsp;stop&nbsp; .-> __end__;
	analyze -. &nbsp;continue&nbsp; .-> check_sandbox;
	check_sandbox -. &nbsp;stop&nbsp; .-> __end__;
	check_sandbox -. &nbsp;continue&nbsp; .-> write_tests;
	check_tests -. &nbsp;stop&nbsp; .-> __end__;
	check_tests -.-> debug;
	check_tests -.-> explain;
	check_tests -. &nbsp;fail&nbsp; .-> finish_failed;
	debug -. &nbsp;stop&nbsp; .-> __end__;
	debug -. &nbsp;fail&nbsp; .-> finish_failed;
	debug -. &nbsp;retest&nbsp; .-> run_tests;
	generate -. &nbsp;stop&nbsp; .-> __end__;
	generate -. &nbsp;continue&nbsp; .-> review;
	review -. &nbsp;stop&nbsp; .-> __end__;
	review -. &nbsp;continue&nbsp; .-> run_tests;
	run_tests -. &nbsp;stop&nbsp; .-> __end__;
	run_tests -. &nbsp;check&nbsp; .-> check_tests;
	run_tests -.-> debug;
	run_tests -.-> explain;
	run_tests -. &nbsp;fail&nbsp; .-> finish_failed;
	write_tests -. &nbsp;stop&nbsp; .-> __end__;
	write_tests -. &nbsp;continue&nbsp; .-> generate;
	explain --> __end__;
	finish_failed --> __end__;
	classDef default fill:#f2f0ff,line-height:1.2
	classDef first fill-opacity:0
	classDef last fill:#bfb6fc

```
