from pathlib import Path
from collections import Counter
import numpy as np

root = Path("datasets/converted")

for a in ["0.7", "1.5", "3.0", "5.0"]:
    path = root / f"zipf_{a}_2m.dat"
    counts = Counter()

    with path.open("rb") as f:
        while block := f.read(13 * 100000):
            for i in range(0, len(block), 13):
                counts[block[i:i+4]] += 1

    frequencies = np.array(
        sorted(counts.values(), reverse=True), dtype=float
    )
    ranks = np.arange(1, len(frequencies) + 1)

    # 对数秩-频率线性回归，得到拟合 Zipf 斜率
    alpha = -np.polyfit(np.log(ranks), np.log(frequencies), 1)[0]

    print(
        f"Zipf_{a}: "
        f"数据包数={int(frequencies.sum()):,}, "
        f"不同元素数={len(counts):,}, "
        f"拟合α={alpha:.3f}"
    )
