from src.features.code_tools import debug_code, explain_code, review_code

BUBBLE = """def bubble_sort(items):
    n = len(items)
    for i in range(n):
        for j in range(n - 1 - i):
            if items[j] > items[j + 1]:
                items[j], items[j + 1] = items[j + 1], items[j]
    return items

numbers = list(map(int, input().split()))
print(" ".join(map(str, bubble_sort(numbers))))
"""

AVERAGE = """def average(numbers):
    total = 0
    for i in range(1, len(numbers)):
        total += numbers[i]
    return total / len(numbers)

nums = list(map(int, input().split()))
print(average(nums))
"""

CRASHY = """words = input().split()
print(words[3])
"""

FACTORIAL = """n = int(input())
result = 0
for i in range(1, n + 1):
    result *= i
print(result)
"""


def show(title: str) -> None:
    print(f"\n{'=' * 12} {title} {'=' * 12}")


def show_outcome(outcome) -> None:
    print(f"\nSTATUS : {outcome.status}")
    print(f"MESSAGE: {outcome.message}")
    if outcome.code:
        print("\n--- resulting code ---")
        print(outcome.code)


show("1. EXPLAIN pasted code (bubble sort)")
result = explain_code("python", BUBBLE)
print("STATUS:", result.status, result.message)
if result.explanation:
    print(result.explanation.to_markdown())

show("2. REVIEW pasted code (average with a bug)")
result = review_code("python", AVERAGE, description="Print the average of the numbers on one line")
print("STATUS:", result.status, result.message)
if result.review:
    print("Summary:", result.review.summary)
    print(result.review.issues_as_text())

show("3. DEBUG: a crash (IndexError)")
show_outcome(
    debug_code("python", CRASHY, sample_input="hello world", on_event=lambda t: print(">>", t))
)

show("4. DEBUG: wrong output (factorial always prints 0)")
show_outcome(
    debug_code(
        "python",
        FACTORIAL,
        problem="It always prints 0",
        sample_input="5",
        expected_output="120",
        on_event=lambda t: print(">>", t),
    )
)

show("5. DEBUG: nothing wrong")
show_outcome(debug_code("python", 'print("hello")', on_event=lambda t: print(">>", t)))