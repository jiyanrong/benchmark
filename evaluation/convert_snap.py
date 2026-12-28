
from pathlib import Path
import struct

root = Path("datasets")
sources = [
    "email-Eu-core-temporal-Dept1.txt",
    "wiki-talk-temporal.txt",
]

for filename in sources:
    src = root / "raw" / "SNAP" / filename
    dst = root / "converted" / filename.replace(".txt", ".dat")

    count = 0
    skipped = 0
    min_time = None
    max_time = None
    out_of_order = 0
    prev_time = None

    with src.open("r", encoding="utf-8") as fin, \
         dst.open("wb") as fout:

        for line in fin:
            line = line.strip()

            if not line or line.startswith("#"):
                continue

            parts = line.split()

            if len(parts) < 3:
                skipped += 1
                continue

            key = int(parts[0])
            timestamp = int(parts[2])

            if not 0 <= key <= 0xFFFFFFFF:
                raise ValueError(f"ID超出32位范围: {key}")

            # 4字节小端ID + 9字节填充
            fout.write(struct.pack("<I", key) + bytes(9))
            count += 1

            min_time = timestamp if min_time is None else min(min_time, timestamp)
            max_time = timestamp if max_time is None else max(max_time, timestamp)

            if prev_time is not None and timestamp < prev_time:
                out_of_order += 1

            prev_time = timestamp

    print(f"\n数据集: {filename}")
    print("记录数量:", count)
    print("跳过的无效行:", skipped)
    print("时间戳逆序次数:", out_of_order)
    print("时间范围:", min_time, "~", max_time)
    print("输出文件:", dst)
    print("输出大小:", dst.stat().st_size, "bytes")
