
from pathlib import Path
from collections import Counter
import subprocess
import math

ROOT = Path(__file__).resolve().parents[1]

DATA = ROOT / "datasets/converted/wiki-talk-temporal.dat"

EXE = (
    ROOT / "algorithms/SpaceSaving/"
    "space-saving-master/space-saving-master/"
    "src/SpaceSaving.exe"
)

PHI = 0.001
K_VALUES = [70, 421]

# 计算真实频率
counts = Counter()
total = 0

with DATA.open("rb") as f:
    while chunk := f.read(13 * 100000):
        for i in range(0, len(chunk), 13):
            key = int.from_bytes(chunk[i:i+4], "little")
            counts[key] += 1
            total += 1

threshold = math.ceil(total * PHI)

true_hh = {
    key for key, freq in counts.items()
    if freq >= threshold
}

print("Dataset:", DATA.name)
print("Total records:", total)
print("HH threshold:", threshold)
print("True HH:", len(true_hh))

for k in K_VALUES:
    result = subprocess.run(
        [str(EXE), str(DATA), "1", str(k), str(k)],
        capture_output=True,
        text=True,
        check=True,
        timeout=300,
    )

    estimates = {}

    for line in result.stdout.splitlines():
        parts = line.split()
        if len(parts) != 2:
            continue

        try:
            key, freq = map(int, parts)
        except ValueError:
            continue

        estimates[key] = freq

    # 方法一：使用Sketch估计频率判断HH
    predicted = {
        key for key, freq in estimates.items()
        if freq >= threshold
    }

    tp = len(predicted & true_hh)
    fp = len(predicted - true_hh)
    fn = len(true_hh - predicted)

    f1 = 2 * tp / (2 * tp + fp + fn) if tp else 0

    # 方法二：诊断用，使用候选项的真实频率判断HH
    oracle = {
        key for key in estimates
        if counts.get(key, 0) >= threshold
    }

    oracle_tp = len(oracle & true_hh)
    oracle_f1 = (
        2 * oracle_tp / (len(oracle) + len(true_hh))
        if oracle_tp else 0
    )

    print(f"\n===== k={k} =====")
    print("Candidate count:", len(estimates))
    print("Predicted HH:", len(predicted))
    print("TP:", tp)
    print("FP:", fp)
    print("FN:", fn)
    print("Sketch F1:", round(f1, 4))
    print("Oracle candidate F1:", round(oracle_f1, 4))

    print("\nFalse positive examples:")
    for key in list(predicted - true_hh)[:10]:
        print(
            "ID:", key,
            "Estimated:", estimates[key],
            "Actual:", counts.get(key, 0)
        )
