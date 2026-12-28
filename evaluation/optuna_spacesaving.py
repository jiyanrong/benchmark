
from pathlib import Path
from collections import Counter
import subprocess
import math
import csv
import optuna

ROOT = Path(__file__).resolve().parents[1]


DATASETS = {
    "MAWI": ROOT / "datasets/converted/MAWI.dat",
}

MEMORY_BUDGETS_KB = [16]
PHI_VALUES = [0.001]
EXE = (
    ROOT / "algorithms/SpaceSaving/"
    "space-saving-master/space-saving-master/"
    "src/SpaceSaving.exe"
)

N_TRIALS = 5



def run_experiment(DATA, MEMORY_KB, PHI, inherited_k=None, dataset_name=None):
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

    history = []

    
    def objective(trial):
        k = trial.suggest_int("num_counters", MIN_K, MAX_K)

        cmd = [
            str(EXE),
            str(DATA),
            "1",
            str(k),
            str(k),
            str(threshold),
        ]

        print("实际执行命令:", cmd)
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=300,
            check=True,
        )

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

        history.append({
            "trial": trial.number,
            "k": k,
            "memory_kb": round(memory_bytes(k) / 1024, 3),
            "precision": precision,
            "recall": recall,
            "f1": f1,
            "aae": aae,
            "are": are,
            "insert_mpps": insert_mpps,
            "hh_query_ms": hh_query_ms,
        })



        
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

    study = optuna.create_study(
        direction="maximize",
        sampler=optuna.samplers.TPESampler(seed=42),
    )

 
    initial_k = [
    1,
    32,
    64,
    128,
    MAX_K,
]
    # 只保留当前内存预算允许的配置
    initial_k = sorted(set(
        k for k in initial_k
        if MIN_K <= k <= MAX_K
    ))

  
    # 继承较小内存预算下找到的最佳k
    if inherited_k is not None:
        if MIN_K <= inherited_k <= MAX_K:
            initial_k.append(inherited_k)

    initial_k = sorted(set(initial_k))

    for k in initial_k:
        study.enqueue_trial({"num_counters": k})


    study.optimize(
        objective,
        n_trials=max(N_TRIALS, len(initial_k))
    )


    print("\n最佳配置:")
    print("k =", study.best_params["num_counters"])
    print("最佳F1 =", study.best_value)

    output = (
        ROOT / "results" /
        f"TEST_SS_{dataset_name}_{MEMORY_KB}KB_phi{PHI}_trials.csv"
    )
    output.parent.mkdir(exist_ok=True)

    with output.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
    f,
    fieldnames=[
        "trial", "k", "memory_kb",
        "precision", "recall", "f1",
        "aae", "are","insert_mpps",
        "hh_query_ms",
    ]
)
        writer.writeheader()
        writer.writerows(history)

    print("实验结果:", output)

    best_k = study.best_params["num_counters"]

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
        "insert_mpps": best_row["insert_mpps"],
        "hh_query_ms": best_row["hh_query_ms"],
    }



if __name__ == "__main__":

    summary = []

    for dataset_name, data_path in DATASETS.items():
        for phi in PHI_VALUES:

            # 每个数据集、每个阈值独立搜索
            inherited_k = None

            # 按内存从小到大优化
            for memory_kb in sorted(MEMORY_BUDGETS_KB):

                print("\n==========================")
                print("Dataset:", dataset_name)
                print("Memory:", memory_kb, "KB")
                print("Phi:", phi)
                print("Inherited k:", inherited_k)
                print("==========================")

                result = run_experiment(
                    data_path,
                    memory_kb,
                    phi,
                    inherited_k,
                    dataset_name
                )

                summary.append(result)

                # 将本轮最佳k交给下一档内存
                inherited_k = result["best_k"]

    summary_path = ROOT / "results/TEST_SS_summary.csv"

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
