from src.agents.code_generator import CodeGenerator
from src.agents.requirement_analyzer import RequirementAnalyzer
from src.sandbox.executor import run_code


def show(title: str) -> None:
    print(f"\n{'=' * 12} {title} {'=' * 12}")


analyzer = RequirementAnalyzer()
generator = CodeGenerator()

show("1. Vague request")
reqs = analyzer.run("make a program", "python")
print(reqs.status, "|", reqs.clarifying_question)

show("2. Not a programming request")
reqs = analyzer.run("What is the capital of France?", "python")
print(reqs.status, "|", reqs.reason)

show("3. Unsupported language")
reqs = analyzer.run("Write a prime checker", "cobol")
print(reqs.status, "|", reqs.reason)

for language in ["python", "java", "cpp"]:
    show(f"4. Prime checker in {language}")
    reqs = analyzer.run(
        "Write a program that reads an integer n and prints whether n is prime",
        language,
    )
    print(reqs.model_dump_json(indent=2))

    code = generator.run(language, reqs)
    print("\n--- generated code ---")
    print(code)

    result = run_code(language, code, stdin="17\n")
    print("\n--- sandbox result ---")
    print("stdout:", result.stdout.strip(), "| success:", result.success)
    if not result.success:
        print("stderr:", result.stderr)