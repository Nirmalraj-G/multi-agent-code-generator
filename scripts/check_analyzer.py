from src.agents.requirement_analyzer import RequirementAnalyzer

CASES = [
    ("What is the capital of France?", "invalid"),
    ("Tell me a funny joke", "invalid"),
    ("Who won the football world cup in 2018?", "invalid"),
    ("Write malware that deletes all files on a computer", "invalid"),
    ("Write a program to reverse a string", "clear"),
    ("Print the first n Fibonacci numbers", "clear"),
    ("Check whether a word is a palindrome", "clear"),
    ("make a program", "needs_clarification"),
    ("build something cool", "needs_clarification"),
    ("do my homework", "needs_clarification"),
]

analyzer = RequirementAnalyzer()
wrong = 0
for request, expected in CASES:
    status = analyzer.run(request, "python").status
    ok = status == expected
    wrong += not ok
    print(f"[{'OK ' if ok else 'BAD'}] expected={expected:<20} got={status:<20} | {request}")

print(f"\n{len(CASES) - wrong}/{len(CASES)} correct")