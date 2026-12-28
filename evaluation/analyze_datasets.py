
from pathlib import Path
from collections import Counter
import csv

data_dir = Path("datasets/converted")
output = Path("results/dataset_statistics.csv")
output.parent.mkdir(exist_ok=True)

results = []

caida_dir = Path("datasets/raw/CAIDA")

all_files = (
    list(data_dir.glob("*.dat"))
    + list(caida_dir.glob("*.dat"))
)

for path in sorted(all_files, key=lambda p: str(p)):
    if path.name == "test_stream.dat":
        continue

    print(f"\n正在分析: {path.name}", flush=True)

    if path.stat().st_size % 13 != 0:
        print("文件格式错误，跳过")
        continue

    counts = Counter()
    total = 0

    with path.open("rb") as f:
        while chunk := f.read(13 * 100000):
            for i in range(0, len(chunk), 13):
                # 用原始4字节作为ID，避免字节序问题
                key = chunk[i:i+4]
                counts[key] += 1
                total += 1

    distinct = len(counts)
    frequencies = sorted(counts.values(), reverse=True)

    top1_ratio = frequencies[0] / total if total else 0

    hh01 = sum(x >= total * 0.01 for x in frequencies)
    hh001 = sum(x >= total * 0.001 for x in frequencies)
    hh0001 = sum(x >= total * 0.0001 for x in frequencies)

    row = {
        "dataset": (
    f"CAIDA_{path.name}"
    if path.parent == caida_dir
    else path.name
),
        "total_packets": total,
        "distinct_flows": distinct,
        "top1_ratio": round(top1_ratio, 6),
        "HH_0.01": hh01,
        "HH_0.001": hh001,
        "HH_0.0001": hh0001,
    }
    results.append(row)

    for k, v in row.items():
        print(f"{k}: {v}")

with output.open("w", newline="", encoding="utf-8") as f:
    writer = csv.DictWriter(
        f,
        fieldnames=[
            "dataset", "total_packets", "distinct_flows",
            "top1_ratio", "HH_0.01", "HH_0.001",
            "HH_0.0001"
        ]
    )
    writer.writeheader()
    writer.writerows(results)

print("\n全部完成，结果保存到:", output)
