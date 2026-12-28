
from pathlib import Path
import pandas as pd
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]

INPUT = ROOT / "results/GRID_SS_MAWI_16KB_phi0.001_results.csv"
OUTPUT = ROOT / "results/analysis_spacesaving"
OUTPUT.mkdir(parents=True, exist_ok=True)

# 读取已有的189组实验结果
df = pd.read_csv(INPUT)
df = df.sort_values("k")

# 检查数据
print("配置总数:", len(df))
print("ARE缺失数量:", df["are"].isna().sum())

# 四项主要性能指标
metrics = {
    "f1": ("F1 Score", "F1", "f1_vs_k.png"),
    "are": ("Average Relative Error", "ARE", "are_vs_k.png"),
    "insert_mpps": (
        "Insertion Throughput",
        "Throughput (Mpps)",
        "throughput_vs_k.png"
    ),
    "hh_query_ms": (
        "HH Query Time",
        "Query Time (ms)",
        "query_time_vs_k.png"
    ),
}

for column, (title, ylabel, filename) in metrics.items():
    plt.figure(figsize=(9, 5))

    # 缺失ARE的配置不会参与对应曲线
    valid = df.dropna(subset=[column])

    plt.plot(
        valid["k"],
        valid[column],
        linewidth=1.5
    )

    plt.xlabel("Number of Counters (k)")
    plt.ylabel(ylabel)
    plt.title(title)
    plt.grid(True, alpha=0.3)
    plt.tight_layout()

    plt.savefig(OUTPUT / filename, dpi=200)
    plt.close()

    print("已保存:", OUTPUT / filename)

print("\n四张性能曲线已生成。")
