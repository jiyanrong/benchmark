
from pathlib import Path

src = Path("datasets/raw/syn.dat")
dst = Path("datasets/converted/syn.dat")

dst.parent.mkdir(parents=True, exist_ok=True)

count = 0

with src.open("rb") as fin, dst.open("wb") as fout:
    while True:
        data = fin.read(4 * 100000)

        if not data:
            break

        if len(data) % 4 != 0:
            raise ValueError("输入文件不是完整的4字节记录")

        for i in range(0, len(data), 4):
            key = data[i:i+4]
            fout.write(key + b"\x00" * 9)
            count += 1

print("转换完成")
print("记录数量:", count)
print("输出大小:", dst.stat().st_size, "bytes")
