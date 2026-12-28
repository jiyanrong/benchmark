
from pathlib import Path
from collections import Counter
import subprocess
import math
import csv

ROOT = Path(__file__).resolve().parents[1]


DATASETS = {
    "Zipf_0.7": ROOT / "datasets/converted/zipf_0.7_2m.dat",
    "Zipf_1.5": ROOT / "datasets/converted/zipf_1.5_2m.dat",
    "Zipf_3.0": ROOT / "datasets/converted/zipf_3.0_2m.dat",
    "Zipf_5.0": ROOT / "datasets/converted/zipf_5.0_2m.dat",
}

MEMORY_BUDGETS_KB = [16, 32, 64]
PHI_VALUES = [0.001, 0.003, 0.005]
EXE = (
    ROOT / "algorithms/SpaceSaving/"
    "space-saving-master/space-saving-master/"
    "src/SpaceSaving.exe"
)


def run_experiment(DATA, MEMORY_KB, PHI, dataset_name=None):
    if dataset_name is None:
        dataset_name = DATA.stem

    MEMORY_BUDGET = MEMORY_KB * 1024


    # SpaceSaving 的主要数据结构内存模型
    def memory_bytes(k):
        slots = 10 + (4 * k // 3)
        space_saving = 24
        hashmap = 32
        children = 32 * k
        parents = 32 * k
        hashmap_arrays = 16 * slots

        return (
            space_saving
            + hashmap
            + children
            + parents
            + hashmap_arrays
        )

    MIN_K = 1
    MAX_K = 1

    while memory_bytes(MAX_K + 1) <= MEMORY_BUDGET:
        MAX_K += 1

    print("最大内存预算:", MEMORY_KB, "KB")
    print("允许的最大k:", MAX_K)
    print("最大k的估算结构内存:", memory_bytes(MAX_K), "bytes")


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

    print("数据集:", DATA.name)
    print("总记录数:", total)
    print("HH阈值:", threshold)
    print("真实HH数量:", len(true_hh))

    
    output = (
    ROOT / "results" / "SpaceSaving" / "Grid" /
    f"GRID_SS_{dataset_name}_{MEMORY_KB}KB_phi{PHI}_results.csv"
)
    output.parent.mkdir(parents=True, exist_ok=True)

    fieldnames = [
        "k", "memory_kb",
        "precision", "recall", "f1",
        "aae", "are", "insert_mpps",
        "hh_query_ms",
    ]

    history = []

    # 加载已有 CSV，恢复已完成的实验
    if output.exists():
        with output.open("r", newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)

            if reader.fieldnames != fieldnames:
                raise RuntimeError(
                    f"CSV columns mismatch: {output}"
                )

            for row in reader:
                restored = {
                    "k": int(row["k"]),
                    "memory_kb": float(row["memory_kb"]),
                    "precision": float(row["precision"]),
                    "recall": float(row["recall"]),
                    "f1": float(row["f1"]),
                    "aae": (
                        float(row["aae"])
                        if row["aae"] not in ("", "None") else None
                    ),
                    "are": (
                        float(row["are"])
                        if row["are"] not in ("", "None") else None
                    ),
                    "insert_mpps": float(row["insert_mpps"]),
                    "hh_query_ms": float(row["hh_query_ms"]),
                }
                history.append(restored)
    timeout_log = (
        ROOT / "results" / "SpaceSaving" / "Grid"
        / "GRID_SS_timeouts.log"
    )
    timed_out_k = set()

    if timeout_log.exists():
        for line in timeout_log.read_text(
            encoding="utf-8-sig"
        ).splitlines():

            parts = dict(
                item.strip().split("=", 1)
                for item in line.split(",")
                if "=" in item
            )

            if (
                parts.get("dataset") == dataset_name
                and parts.get("memory_kb") == str(MEMORY_KB)
                and parts.get("phi") == str(PHI)
            ):
                timed_out_k.add(int(parts["k"]))

    completed_k = {row["k"] for row in history}

    if len(completed_k) != len(history):
        raise RuntimeError(f"Duplicate k found in {output}")

    print(f"已恢复 {len(completed_k)} 个 k 的实验结果")

    
    def evaluate_k(k):

        cmd = [
            str(EXE),
            str(DATA),
            "1",
            str(k),
            str(k),
            str(threshold),
        ]

        print("实际执行命令:", cmd)

        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=300,
                check=True,
            )

        except subprocess.TimeoutExpired:
            timeout_log = (
                ROOT / "results" / "SpaceSaving" / "Grid"
                / "GRID_SS_timeouts.log"
            )

            with timeout_log.open("a", encoding="utf-8") as f:
                f.write(
                    f"dataset={dataset_name}, "
                    f"memory_kb={MEMORY_KB}, "
                    f"phi={PHI}, "
                    f"k={k}, "
                    f"timeout=300\n"
                )

            print(
                f"[TIMEOUT] dataset={dataset_name}, "
                f"memory={MEMORY_KB}KB, phi={PHI}, k={k}"
            )
            timed_out_k.add(k)
            return

        insert_mpps = None

        for line in result.stderr.splitlines():
            if line.startswith("INSERT_MPPS="):
                insert_mpps = float(line.split("=", 1)[1])
                break

        hh_query_ms = None

        for line in result.stderr.splitlines():
            if line.startswith("HH_QUERY_MS="):
                hh_query_ms = float(line.split("=", 1)[1])
                break

        if hh_query_ms is None:
            raise RuntimeError(
                "SpaceSaving did not output HH_QUERY_MS"
            )

        if insert_mpps is None:
            raise RuntimeError(
                "SpaceSaving did not output INSERT_MPPS"
            )

        predicted = set()
        estimated_freq = {}


        for line in result.stdout.splitlines():
            parts = line.split()

            if len(parts) != 3:
                continue

            try:
                key = int(parts[0])
                freq = int(parts[1])
                error = int(parts[2])
            except ValueError:
                continue

            if freq >= threshold:
                predicted.add(key)
                estimated_freq[key] = freq

        correct = len(predicted & true_hh)

        precision = (
            correct / len(predicted) if predicted else 0.0
        )
        recall = (
            correct / len(true_hh) if true_hh else 0.0
        )

        f1 = (
            2 * precision * recall / (precision + recall)
            if precision + recall else 0.0
        )

        correct_hh = predicted & true_hh

        if correct_hh:
            aae = sum(
                abs(estimated_freq[key] - counts[key])
                for key in correct_hh
            ) / len(correct_hh)

            are = sum(
                abs(estimated_freq[key] - counts[key]) / counts[key]
                for key in correct_hh
            ) / len(correct_hh)
        else:
            aae = None
            are = None

        
        row = {
            "k": k,
            "memory_kb": round(memory_bytes(k) / 1024, 3),
            "precision": precision,
            "recall": recall,
            "f1": f1,
            "aae": aae,
            "are": are,
            "insert_mpps": insert_mpps,
            "hh_query_ms": hh_query_ms,
        }

        # 每完成一个 k，立即追加到 CSV
        need_header = (
            not output.exists()
            or output.stat().st_size == 0
        )

        with output.open("a", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)

            if need_header:
                writer.writeheader()

            writer.writerow(row)

        history.append(row)
        completed_k.add(k)




        
        print(
            f"k={k}, "
            f"Precision={precision:.4f}, "
            f"Recall={recall:.4f}, "
            f"F1={f1:.4f}, "
            f"AAE={aae:.4f}, " if aae is not None else
            f"k={k}, Precision={precision:.4f}, Recall={recall:.4f}, F1={f1:.4f}, AAE=N/A, ",
            end=""
        )
        print(f"ARE={are:.6f}" if are is not None else "ARE=N/A")


        return f1

        # 遍历所有合法参数
    
    for k in range(MIN_K, MAX_K + 1):

        if k in completed_k:
            print(f"Skipping completed k={k}")
            continue

        if k in timed_out_k:
            print(f"Skipping timed-out k={k}")
            continue
  
        print(f"\n正在测试 k={k}/{MAX_K}")
        evaluate_k(k)

    if not history:
        raise RuntimeError(
        f"没有成功完成的实验: {dataset_name}, "
        f"{MEMORY_KB}KB, phi={PHI}"
    )

    # 从所有遍历结果中选择 F1 最高的配置
    best_row = max(history, key=lambda row: row["f1"])

    best_k = best_row["k"]
    best_f1 = best_row["f1"]

    print("\n最佳配置:")
    print("k =", best_k)
    print("最佳F1 =", best_f1)
    print("实验结果:", output)


    best_row = next(
        row for row in history
        if row["k"] == best_k
    )

    return {
        "dataset": dataset_name,
        "memory_budget_kb": MEMORY_KB,
        "phi": PHI,
        "best_k": best_k,
        "memory_kb": best_row["memory_kb"],
        "precision": best_row["precision"],
        "recall": best_row["recall"],
        "f1": best_row["f1"],
        "aae": best_row["aae"],
        "are": best_row["are"],
        "insert_mpps": best_row["insert_mpps"],
        "hh_query_ms": best_row["hh_query_ms"],
    }



if __name__ == "__main__":

    summary = []

    for dataset_name, data_path in DATASETS.items():
        for phi in PHI_VALUES:

            # 按内存从小到大优化
            for memory_kb in sorted(MEMORY_BUDGETS_KB):

                print("\n==========================")
                print("Dataset:", dataset_name)
                print("Memory:", memory_kb, "KB")
                print("Phi:", phi)
                print("==========================")

                result = run_experiment(
                    data_path,
                    memory_kb,
                    phi,
                    dataset_name
               )

                summary.append(result)

             
    summary_path = ROOT / "results/GRID_SS_summary.csv"

    with summary_path.open(
        "w", newline="", encoding="utf-8"
    ) as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "dataset",
                "memory_budget_kb",
                "phi",
                "best_k",
                "memory_kb",
                "precision",
                "recall",
                "f1",
                "aae",
                "are",
                "insert_mpps",
                "hh_query_ms",
]
        )
        writer.writeheader()
        writer.writerows(summary)

    print("\nSummary saved:", summary_path)
