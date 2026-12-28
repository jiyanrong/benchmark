
from pathlib import Path
from collections import Counter
import subprocess
import math
import csv
import shutil
ROOT = Path(__file__).resolve().parents[1]
import re

names = [f"CAIDA_{i}" for i in range(11)]
names += ["MAWI", "Synthetic", "WikiTalk", "Email"]

folder = ROOT / "datasets" / "converted"
files = list(folder.rglob("*.dat"))

DATASETS = {}

for name in names:
    if name.startswith("CAIDA_"):
        number = name.split("_")[1]
        pattern = rf"caida[_-]?{number}(?!\d)"
        matches = [
            p for p in files
            if re.search(pattern, p.stem, re.I)
        ]
    else:
        keyword = name.lower()
        matches = [
            p for p in files
            if keyword in p.stem.lower()
            and "zipf" not in p.stem.lower()
        ]

    if len(matches) != 1:
        raise RuntimeError(
            f"{name}: 找到 {len(matches)} 个匹配文件：{matches}"
        )

    DATASETS[name] = matches[0]

print("\n========== 15个实验数据集 ==========")
for name, path in DATASETS.items():
    print(name, "->", path.name)import re

names = [f"CAIDA_{i}" for i in range(11)]
names += ["MAWI", "Synthetic", "WikiTalk", "Email"]

folder = ROOT / "datasets" / "converted"
files = list(folder.rglob("*.dat"))

DATASETS = {}

for name in names:
    if name.startswith("CAIDA_"):
        number = name.split("_")[1]
        pattern = rf"caida[_-]?{number}(?!\d)"
        matches = [
            p for p in files
            if re.search(pattern, p.stem, re.I)
        ]
    else:
        keyword = name.lower()
        matches = [
            p for p in files
            if keyword in p.stem.lower()
            and "zipf" not in p.stem.lower()
        ]

    if len(matches) != 1:
        raise RuntimeError(
            f"{name}: 找到 {len(matches)} 个匹配文件：{matches}"
        )

    DATASETS[name] = matches[0]

print("\n========== 15个实验数据集 ==========")
for name, path in DATASETS.items():
    print(name, "->", path.name)

MEMORY_BUDGETS_KB = [16, 32, 64]
PHI_VALUES = [0.001, 0.003, 0.005]
SEEDS = [13]



# Elastic Sketch 源码
DEMO_DIR = (
    ROOT / "algorithms/Elasticsketch/"
    "ElasticSketchCode/src/CPU/demo"
)

SOURCE = DEMO_DIR / "hh_runner.cpp"
HASH_SOURCE = DEMO_DIR.parent / "common/BOBHash32.cpp"

# Grid Search 专用可执行文件
EXE = DEMO_DIR / "hh_runner_grid.exe"






def compile_elastic(memory_kb, bucket_num, light_bytes, seed=13):
    """编译 Elastic Sketch，并缓存相同配置的可执行文件"""

    cache_dir = Path(__file__).resolve().parents[1] / "build_cache" / "elastic"
    cache_dir.mkdir(parents=True, exist_ok=True)

    cache_exe = cache_dir / (
    f"elastic_independent_{memory_kb}KB_bucket{bucket_num}_light{light_bytes}_seed{seed}.exe"
)

    # 检查 C++ 源码和头文件是否比缓存更新
    cpu_dir = DEMO_DIR.parent
    dependencies = [SOURCE, HASH_SOURCE]
    dependencies.extend(cpu_dir.rglob("*.h"))
    dependencies.extend(cpu_dir.rglob("*.hpp"))

    latest_source_time = max(
        p.stat().st_mtime_ns
        for p in dependencies
        if p.is_file()
    )

    cache_valid = (
        cache_exe.is_file()
        and cache_exe.stat().st_mtime_ns >= latest_source_time
    )

    if cache_valid:
        print(
            f"[CACHE HIT] Memory={memory_kb}KB, "
            f"BUCKET_NUM={bucket_num}"
        )
    else:
        print(
            f"[COMPILING] Memory={memory_kb}KB, "
            f"BUCKET_NUM={bucket_num}"
        )

        cmd = [
            "g++",
            "-O2",
            "-std=c++14",
            "-march=native",
            f"-DTOTAL_KB={memory_kb}",
            f"-DBUCKET_NUM={bucket_num}",
            f"-DLIGHT_BYTES={light_bytes}",
            f"-DELASTIC_SEED={seed}",
            "-o",
            str(cache_exe),
            str(SOURCE),
            str(HASH_SOURCE),
        ]

        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            cwd=DEMO_DIR,
        )

        if result.returncode != 0:
            cache_exe.unlink(missing_ok=True)
            raise RuntimeError(
                f"Elastic Sketch 编译失败\n"
                f"Memory={memory_kb}KB, "
                f"BUCKET_NUM={bucket_num}\n"
                f"{result.stderr}"
            )

    # 保持原来的 EXE 路径，避免修改 run_elastic()
    shutil.copy2(cache_exe, EXE)

    return EXE


def get_bucket_range(memory_kb):
    """计算当前内存预算下的候选 Bucket 范围"""

    total_bytes = memory_kb * 1024

    # 与 hh_runner.cpp 保持一致
    reserved_bytes = 2048
    configurable_bytes = total_bytes - reserved_bytes

    bucket_bytes = 64
    min_light_bytes = 64

    min_buckets = 1
    max_buckets = (
        configurable_bytes - min_light_bytes
    ) // bucket_bytes

    if max_buckets < min_buckets:
        raise ValueError("内存预算不足")

    return range(min_buckets, max_buckets + 1)


def run_elastic(data_path, threshold):
    """运行 Elastic Sketch，读取 HH 结果和性能指标"""

    cmd = [
        str(EXE),
        str(data_path),
        str(threshold),
    ]

    result = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=300,
        check=True,
        cwd=DEMO_DIR,
    )

    # 解析 HH 候选：stdout 每行是 id count
    estimated = {}

    for line in result.stdout.splitlines():
        parts = line.strip().split()

        if len(parts) != 2:
            raise RuntimeError(
                f"无法解析 Elastic HH 输出: {line}"
            )

        key = int(parts[0])
        freq = int(parts[1])

        # 避免重复候选影响结果
        estimated[key] = freq

    # 解析 stderr 中的性能指标
    metrics = {}

    for line in result.stderr.splitlines():
        if "=" not in line:
            continue

        name, value = line.strip().split("=", 1)

        if name in (
            "INSERT_MPPS",
            "HH_QUERY_MS",
            "ELASTIC_OBJECT_BYTES",
            "BUCKET_NUM",
            "LIGHT_BYTES",
        ):
            metrics[name] = float(value)

    required = [
        "INSERT_MPPS",
        "HH_QUERY_MS",
        "ELASTIC_OBJECT_BYTES",
        "BUCKET_NUM",
        "LIGHT_BYTES",
    ]

    for name in required:
        if name not in metrics:
            raise RuntimeError(
                f"Elastic Sketch 未输出 {name}"
            )

    return estimated, metrics

# 缓存每个数据集的真实频率统计
GROUND_TRUTH_CACHE = {}

def calculate_ground_truth(data_path, phi):
    """计算真实 HH；同一数据集的真实频率只读取一次"""

    data_path = Path(data_path).resolve()

    if data_path in GROUND_TRUTH_CACHE:
        counts, total = GROUND_TRUTH_CACHE[data_path]
        print(f"[GROUND TRUTH CACHE HIT] {data_path.name}")

    else:
        counts = Counter()
        total = 0

        with data_path.open("rb") as f:
            while chunk := f.read(13 * 100000):
                for i in range(0, len(chunk) - 12, 13):
                    key = int.from_bytes(
                        chunk[i:i + 4],
                        "little"
                    )
                    counts[key] += 1
                    total += 1

        GROUND_TRUTH_CACHE[data_path] = (counts, total)

        print(f"[GROUND TRUTH COMPUTED] {data_path.name}")

    # φ 不同，真实 HH 阈值和集合也不同
    threshold = math.ceil(total * phi)

    true_hh = {
        key
        for key, freq in counts.items()
        if freq >= threshold
    }

    return counts, total, threshold, true_hh


def calculate_metrics(estimated, counts, true_hh):
    """计算 HH 检测准确率和频率估计误差"""

    predicted_hh = set(estimated.keys())
    correct_hh = predicted_hh & true_hh

    # Precision
    precision = (
        len(correct_hh) / len(predicted_hh)
        if predicted_hh else 0.0
    )

    # Recall
    recall = (
        len(correct_hh) / len(true_hh)
        if true_hh else 0.0
    )

    # F1
    f1 = (
        2 * precision * recall / (precision + recall)
        if precision + recall > 0
        else 0.0
    )

    # AAE 和 ARE：只对正确检测出的真实 HH 计算
    if correct_hh:
        aae = sum(
            abs(estimated[key] - counts[key])
            for key in correct_hh
        ) / len(correct_hh)

        are = sum(
            abs(estimated[key] - counts[key]) / counts[key]
            for key in correct_hh
        ) / len(correct_hh)
    else:
        aae = None
        are = None

    return {
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "aae": aae,
        "are": are,
    }


def run_experiment(data_path, phi, dataset_name, seed=13):

    counts, total, threshold, true_hh = calculate_ground_truth(
        data_path, phi
    )

    print(f"\nDataset={dataset_name}, Phi={phi}")
    print(f"Total={total}, TrueHH={len(true_hh)}")

    output = (
        ROOT / "results" /
        f"GRID_ELASTIC_SHARED_{dataset_name}_phi{phi}_seed{seed}_results.csv"
    )
    output.parent.mkdir(parents=True, exist_ok=True)

    fieldnames = [
        "bucket_num",
        "light_bytes",
        "memory_budget_kb",
        "object_bytes",
        "precision",
        "recall",
        "f1",
        "aae",
        "are",
        "insert_mpps",
        "hh_query_ms",
    ]

    history = []

    if output.exists():
        with output.open("r", newline="", encoding="utf-8") as f:
            history = list(csv.DictReader(f))

    completed = {
        (int(r["bucket_num"]), int(r["light_bytes"])): r
        for r in history
    }

    # 已测试配置表明当前实现的固定辅助内存为1092字节。
    # 每次实际运行都要验证，不一致则停止，防止错误剪枝。
    OVERHEAD_BYTES = 1092
    max_budget = max(MEMORY_BUDGETS_KB) * 1024

    best = None

    # 按 HeavyPart + LightPart 总空间从小到大搜索
    for part_bytes in range(128, max_budget + 1, 64):

        expected_memory = part_bytes + OVERHEAD_BYTES

        if expected_memory > max_budget:
            break

        # 穷举该总空间下所有合法的 Heavy/Light 分配
        for bucket_num in range(1, part_bytes // 64):

            light_bytes = part_bytes - bucket_num * 64
            key = (bucket_num, light_bytes)

            if key in completed:
                row = completed[key]

            else:
                print(
                    f"Testing Bucket={bucket_num}, "
                    f"Light={light_bytes}"
                )

                compile_elastic(
                    64, bucket_num, light_bytes, seed
                )

                estimated, performance = run_elastic(
                    data_path, threshold
                )

                if int(performance["BUCKET_NUM"]) != bucket_num:
                    raise RuntimeError("BUCKET_NUM mismatch")

                if int(performance["LIGHT_BYTES"]) != light_bytes:
                    raise RuntimeError("LIGHT_BYTES mismatch")

                object_bytes = int(
                    performance["ELASTIC_OBJECT_BYTES"]
                )
                sketch_bytes = object_bytes + 4

                if sketch_bytes != expected_memory:
                    raise RuntimeError(
                        f"Memory model mismatch: "
                        f"expected={expected_memory}, "
                        f"actual={sketch_bytes}"
                    )

                accuracy = calculate_metrics(
                    estimated, counts, true_hh
                )

                row = {
                    "bucket_num": bucket_num,
                    "light_bytes": light_bytes,
                    "memory_budget_kb": 64,
                    "object_bytes": object_bytes,
                    **accuracy,
                    "insert_mpps": performance["INSERT_MPPS"],
                    "hh_query_ms": performance["HH_QUERY_MS"],
                }

                with output.open(
                    "a", newline="", encoding="utf-8"
                ) as f:
                    writer = csv.DictWriter(
                        f, fieldnames=fieldnames
                    )
                    if f.tell() == 0:
                        writer.writeheader()
                    writer.writerow(row)

                completed[key] = row

            actual_memory = int(row["object_bytes"]) + 4

            if actual_memory != expected_memory:
                raise RuntimeError(
                    "Cached memory does not match current model"
                )

            if row["are"] in ("", None):
                continue

            if (
                float(row["f1"]) >= 0.90
                and float(row["are"]) <= 0.05
            ):
                if (
                    best is None
                    or float(row["f1"]) > float(best["f1"])
                ):
                    best = row

        # 当前内存档位的所有配置均已检查
        if best is not None:
            print("\nMINIMUM QUALIFIED MEMORY FOUND")
            print("Bucket:", best["bucket_num"])
            print("Light:", best["light_bytes"])
            print("Memory:", int(best["object_bytes"]) + 4)
            print("F1:", best["f1"])
            print("ARE:", best["are"])
            break

    for budget in MEMORY_BUDGETS_KB:
        if (
            best is not None
            and int(best["object_bytes"]) + 4 <= budget * 1024
        ):
            print(f"{budget}KB: QUALIFIED")
        else:
            print(f"{budget}KB: NO QUALIFIED CONFIG FOUND")

    print("Results:", output)

    return best


if __name__ == "__main__":
    for dataset_name, data_path in DATASETS.items():
        for phi in PHI_VALUES:
            for seed in SEEDS:
                run_experiment(
                    data_path,
                    phi,
                    dataset_name,
                    seed=seed
                )