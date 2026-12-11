import argparse

from src.workflow.graph import get_pipeline


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the full multi-agent workflow.")
    parser.add_argument("request", help="what the program should do, in plain English")
    parser.add_argument("--language", "-l", default="python")
    args = parser.parse_args()

    final: dict = {}
    for node, update, final in get_pipeline().stream(args.request, args.language):
        for event in update.get("events", []):
            print(f">> [{node}] {event}")

    print("\n" + "=" * 60)
    print("STATUS :", final.get("status"))
    print("MESSAGE:", final.get("message"))

    if final.get("code"):
        print("\n--- CODE ---")
        print(final["code"])

    report = final.get("report")
    if report:
        print("\n--- TESTS ---")
        for r in report.results:
            mark = "PASS" if r.passed else "FAIL"
            print(
                f"[{mark}] {r.scenario.name}: input={r.scenario.input.strip()!r} "
                f"expected={r.scenario.expected_output.strip()!r}"
            )

    review = final.get("review")
    if review:
        print("\n--- REVIEW (advice only) ---")
        print(review.issues_as_text())

    explanation = final.get("explanation")
    if explanation:
        print("\n--- EXPLANATION ---")
        print(explanation.to_markdown())


if __name__ == "__main__":
    main()