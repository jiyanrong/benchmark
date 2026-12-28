
from pathlib import Path
from collections import Counter

data = Path("datasets/converted/wiki-talk-temporal.dat")
result = Path("results/ss_error_full.txt")

# 统计真实频率
truth = Counter()

with data.open("rb") as f:
    while chunk := f.read(13 * 10000):
        for i in range(0, len(chunk), 13):
            key = int.from_bytes(chunk[i:i+4], "little")
            truth[key] += 1

# 验证误差保证
errors = []
estimates = {}
total_estimated = 0

for line in result.read_text(encoding="utf-16").splitlines():
    key, count, error = map(int, line.split())

    if key in estimates:
        errors.append(f"重复元素: {key}")

    estimates[key] = count
    total_estimated += count

    actual = truth.get(key, 0)

    if not (count - error <= actual <= count):
        errors.append(
            f"ID={key}, count={count}, "
            f"error={error}, actual={actual}"
        )

print("Data records:", sum(truth.values()))
print("Candidate count:", len(estimates))
print("Sum of counters:", total_estimated)
print("Error bound violations:", len(errors))

for e in errors[:10]:
    print(e)

if not errors and total_estimated == sum(truth.values()):
    print("Verification: PASS")
else:
    print("Verification: FAIL")

