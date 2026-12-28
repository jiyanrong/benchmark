from collections import Counter
from pathlib import Path
import csv

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "datasets" / "raw" / "test_stream.txt"
RESULTS = ROOT / "results"

# 高频项阈值比例：20%
PHI = 0.2

files = {
    "SpaceSaving": "spacesaving_candidates_utf8.txt",
    "ElasticSketch": "elastic_candidates.txt",
    "HeavyLocker": "heavylocker_candidates.txt",
}

# 1. 统计真实频率
with open(DATA, "r", encoding="utf-8-sig") as f:
    stream = [int(line.strip()) for line in f if line.strip()]

true_counts = Counter(stream)
threshold = len(stream) * PHI

true_hh = {
    item for item, count in true_counts.items()
    if count >= threshold
}

# 2. 读取各个算法输出的候选项
def load_candidates(path):
    candidates = {}

    with open(path, "r", encoding="utf-8-sig") as f:
        for line in f:
            parts = line.strip().split()
            if not parts:
                continue
            item = int(parts[0])
            count = int(parts[1])
            candidates[item] = count

    return candidates

# 3. 统一计算评价指标
rows = []

for name, filename in files.items():
    candidates = load_candidates(RESULTS / filename)

    predicted = {
        item for item, count in candidates.items()
        if count >= threshold
    }

    tp = len(predicted & true_hh)
    precision = tp / len(predicted) if predicted else 0.0
    recall = tp / len(true_hh) if true_hh else 0.0

    f1 = (
        2 * precision * recall / (precision + recall)
        if precision + recall > 0 else 0.0
    )

    rows.append([
        name, len(true_hh), len(predicted),
        tp, precision, recall, f1
    ])

    print(
        f"{name}: Precision={precision:.4f}, "
        f"Recall={recall:.4f}, F1={f1:.4f}"
    )

# 4. 保存统一评价结果
output = RESULTS / "comparison.csv"

with open(output, "w", newline="", encoding="utf-8") as f:
    writer = csv.writer(f)
    writer.writerow([
        "Algorithm", "TrueHH", "PredictedHH",
        "TP", "Precision", "Recall", "F1"
    ])
    writer.writerows(rows)

print(f"\n结果已保存：{output}")
