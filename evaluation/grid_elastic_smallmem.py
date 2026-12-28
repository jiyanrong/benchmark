
from pathlib import Path
from collections import Counter
import subprocess
import math
import csv
import shutil

ROOT = Path(__file__).resolve().parents[1]

DATASETS = {
    "Zipf_0.7": ROOT / "datasets/converted/zipf_0.7_2m.dat",
    "Zipf_1.5": ROOT / "datasets/converted/zipf_1.5_2m.dat",
    "Zipf_3.0": ROOT / "datasets/converted/zipf_3.0_2m.dat",
    "Zipf_5.0": ROOT / "datasets/converted/zipf_5.0_2m.dat",
}

MEMORY_BUDGETS_KB = [3, 4, 5, 6, 7, 8, 9, 10, 11, 12]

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






def compile_elastic(memory_kb, bucket_num, seed=13):
    """编译 Elastic Sketch，并缓存相同配置的可执行文件"""

    cache_dir = Path(__file__).resolve().parents[1] / "build_cache" / "elastic"
    cache_dir.mkdir(parents=True, exist_ok=True)

    cache_exe = cache_dir / (
    f"elastic_{memory_kb}KB_bucket{bucket_num}_seed{seed}.exe"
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


def run_experiment(data_path, memory_kb, phi, dataset_name, seed=13):
    """遍历 Elastic Sketch 的 Bucket 配置并保存全部指标"""

    # 真实频率只计算一次
    counts, total, threshold, true_hh = calculate_ground_truth(
        data_path, phi
    )

    print("\n==========================")
    print("Dataset:", dataset_name)
    print("Memory:", memory_kb, "KB")
    print("Phi:", phi)
    print("Total records:", total)
    print("HH threshold:", threshold)
    print("True HH:", len(true_hh))
    print("==========================")

    bucket_range = get_bucket_range(memory_kb)

    output = (
    ROOT / "results" /
    f"SMALLMEM_GRID_ELASTIC_{dataset_name}_{memory_kb}KB_phi{phi}_seed{seed}_results.csv"
)

    output.parent.mkdir(parents=True, exist_ok=True)

    fieldnames = [
        "bucket_num",
        "memory_budget_kb",
        "object_bytes",
        "light_bytes",
        "precision",
        "recall",
        "f1",
        "aae",
        "are",
        "insert_mpps",
        "hh_query_ms",
    ]


    history = []

    # 读取已有的实验结果，实现断点续跑
    if output.exists():
        with output.open("r", newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            history = list(reader)

    completed_buckets = {
        int(row["bucket_num"])
        for row in history
    }

    for bucket_num in bucket_range:

        # 已完成的配置直接跳过
        if bucket_num in completed_buckets:
            print(f"Skipping completed BUCKET_NUM={bucket_num}")
            continue

        print(f"\nTesting BUCKET_NUM={bucket_num}")

        # 编译当前配置
        compile_elastic(memory_kb, bucket_num, seed)

        # 输入数据流，获取 HH 和性能指标
        estimated, performance = run_elastic(
            data_path, threshold
        )

        # 检查编译参数是否生效
        if int(performance["BUCKET_NUM"]) != bucket_num:
            raise RuntimeError("BUCKET_NUM mismatch")

        
        object_bytes = int(performance["ELASTIC_OBJECT_BYTES"])

        # BOBHash32 只有一个 uint32_t 成员，当前编译环境下为 4 字节
        hash_bytes = 4

        # HH 检测所需 Sketch 数据结构的逻辑内存
        sketch_bytes = object_bytes + hash_bytes

        if sketch_bytes > memory_kb * 1024:
            raise RuntimeError(
                f"Sketch exceeds memory budget: "
                f"{sketch_bytes} > {memory_kb * 1024}"
            )


        # 计算五项准确性指标
        accuracy = calculate_metrics(
            estimated, counts, true_hh
        )

        row = {
            "bucket_num": bucket_num,
            "memory_budget_kb": memory_kb,
            "object_bytes": object_bytes,
            "light_bytes": int(performance["LIGHT_BYTES"]),
            **accuracy,
            "insert_mpps": performance["INSERT_MPPS"],
            "hh_query_ms": performance["HH_QUERY_MS"],
        }

        history.append(row)

        print(
            f"Bucket={bucket_num}, "
            f"F1={accuracy['f1']:.6f}, "
            f"INSERT_MPPS={performance['INSERT_MPPS']:.6f}, "
            f"HH_QUERY_MS={performance['HH_QUERY_MS']:.6f}"
        )

        
        # 每完成一个 Bucket，只追加当前结果
        # 已存在的 CSV 不重复写表头
        need_header = (
            not output.exists()
            or output.stat().st_size == 0
        )

        with output.open("a", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)

            if need_header:
                writer.writeheader()

            writer.writerow(row)


    print("\nGrid Search completed:", output)

    return history



if __name__ == "__main__":
    for dataset_name, data_path in DATASETS.items():
        for memory_kb in MEMORY_BUDGETS_KB:
            for phi in PHI_VALUES:
                for seed in SEEDS:
                    run_experiment(
                        data_path,
                        memory_kb,
                        phi,
                        dataset_name,
                        seed=seed
                    )
