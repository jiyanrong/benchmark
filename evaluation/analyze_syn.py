
import struct
from collections import Counter
from pathlib import Path

path = Path("datasets/raw/syn.dat")
counts = Counter()
total = 0

with path.open("rb") as f:
    while chunk := f.read(4 * 100000):
        if len(chunk) % 4 != 0:
            raise ValueError("文件长度不是4字节的整数倍")

        for (key,) in struct.iter_unpack("<I", chunk):
            counts[key] += 1
            total += 1

print("总记录数:", total)
print("不同元素数量:", len(counts))

print("\n频率最高的10个元素:")
for key, freq in counts.most_common(10):
    print(key, freq)

print("\n不同HH阈值下的真实重项数量:")
for phi in [0.01, 0.001, 0.0001]:
    threshold = total * phi
    hh_count = sum(freq >= threshold for freq in counts.values())
    print(f"phi={phi}: {hh_count} 个")
