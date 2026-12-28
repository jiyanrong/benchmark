
import csv
import math

import optuna
from optuna.distributions import IntDistribution

from grid_elastic import (
    ROOT,
    DATASETS,
    MEMORY_BUDGETS_KB,
    PHI_VALUES,
    compile_elastic,
    get_bucket_range,
    run_elastic,
    calculate_ground_truth,
    calculate_metrics,
)

# 与 Grid Search 保持一致
SEED = 13
N_TRIALS = 30

OUTPUT_DIR = ROOT / "results" / "Elastic" / "Optuna"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

FIELDS = [
    "trial",
    "bucket_num",
    "memory_budget_kb",
    "object_bytes",
    "light_bytes",
    "memory_kb",
    "precision",
    "recall",
    "f1",
    "aae",
    "are",
    "insert_mpps",
    "hh_query_ms",
]

SUMMARY_FIELDS = [
    "dataset",
    "memory_budget_kb",
    "phi",
    "best_bucket_num",
    "memory_kb",
    "precision",
    "recall",
    "f1",
    "aae",
    "are",
    "insert_mpps",
    "hh_query_ms",
]


def read_csv(path):
    if not path.exists():
        return []

    with path.open("r", newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def append_csv(path, row):
    exists = path.exists() and path.stat().st_size > 0

    with path.open("a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)

        if not exists:
            writer.writeheader()

        writer.writerow(row)
        f.flush()


def run_group(dataset_name, data_path, memory_kb, phi):
    output = OUTPUT_DIR / (
        f"OPTUNA_ELASTIC_{dataset_name}_{memory_kb}KB_"
        f"phi{phi}_seed{SEED}_trials.csv"
    )

    rows = read_csv(output)

    if len(rows) > N_TRIALS:
        raise RuntimeError(f"Too many saved trials: {output}")

    bucket_range = get_bucket_range(memory_kb)
    low = bucket_range.start
    high = bucket_range.stop - 1

    sampler = optuna.samplers.TPESampler(seed=SEED)
    study = optuna.create_study(
        direction="maximize",
        sampler=sampler,
    )

    # 从已经保存的 CSV 恢复 Optuna 历史
    for expected_index, row in enumerate(rows):
        if int(row["trial"]) != expected_index:
            raise RuntimeError(
                f"Invalid trial sequence in {output}"
            )

        bucket = int(row["bucket_num"])
        score = float(row["f1"])

        if not (low <= bucket <= high):
            raise RuntimeError(f"Invalid bucket: {bucket}")

        if not math.isfinite(score) or not 0 <= score <= 1:
            raise RuntimeError(f"Invalid F1: {score}")

        study.add_trial(
            optuna.trial.create_trial(
                params={"bucket_num": bucket},
                distributions={
                    "bucket_num": IntDistribution(low, high)
                },
                value=score,
            )
        )

    print(
        f"\nDataset={dataset_name}, "
        f"Memory={memory_kb}KB, phi={phi}, "
        f"restored={len(rows)}/{N_TRIALS}",
        flush=True,
    )

    if len(rows) < N_TRIALS:
        counts, total, threshold, true_hh = (
            calculate_ground_truth(data_path, phi)
        )

        for index in range(len(rows), N_TRIALS):
            trial = study.ask()
            bucket_num = trial.suggest_int(
                "bucket_num", low, high
            )

            print(
                f"Trial {index + 1}/{N_TRIALS}: "
                f"BUCKET_NUM={bucket_num}",
                flush=True,
            )

            # 复用 Grid Search 的编译和执行函数
            compile_elastic(memory_kb, bucket_num, SEED)

            estimated, perf = run_elastic(
                data_path, threshold
            )

            if int(perf["BUCKET_NUM"]) != bucket_num:
                raise RuntimeError("BUCKET_NUM mismatch")

            # 与 Grid Search 使用相同的内存统计方法
            object_bytes = int(perf["ELASTIC_OBJECT_BYTES"])
            sketch_bytes = object_bytes + 4

            if sketch_bytes > memory_kb * 1024:
                raise RuntimeError(
                    f"Memory budget exceeded: {sketch_bytes}"
                )

            accuracy = calculate_metrics(
                estimated, counts, true_hh
            )

            row = {
                "trial": index,
                "bucket_num": bucket_num,
                "memory_budget_kb": memory_kb,
                "object_bytes": object_bytes,
                "light_bytes": int(perf["LIGHT_BYTES"]),
                "memory_kb": sketch_bytes / 1024,
                **accuracy,
                "insert_mpps": perf["INSERT_MPPS"],
                "hh_query_ms": perf["HH_QUERY_MS"],
            }

            append_csv(output, row)
            rows.append(row)

            study.tell(trial, float(accuracy["f1"]))

    # 先最大化 F1，F1 相同时优先选择更少内存
    best = min(
        rows,
        key=lambda row: (
            -float(row["f1"]),
            float(row["memory_kb"]),
        ),
    )

    print(
        f"BEST bucket={best['bucket_num']}, "
        f"F1={best['f1']}, "
        f"Memory={best['memory_kb']}KB",
        flush=True,
    )

    return {
        "dataset": dataset_name,
        "memory_budget_kb": memory_kb,
        "phi": phi,
        "best_bucket_num": best["bucket_num"],
        **{
            name: best[name]
            for name in SUMMARY_FIELDS[4:]
        },
    }


def save_summary(rows):
    path = OUTPUT_DIR / "OPTUNA_ELASTIC_summary.csv"

    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=SUMMARY_FIELDS,
        )
        writer.writeheader()
        writer.writerows(rows)


def main():
    summary_path = OUTPUT_DIR / "OPTUNA_ELASTIC_summary.csv"
    previous = read_csv(summary_path)

    summary = {
        (
            row["dataset"],
            int(row["memory_budget_kb"]),
            float(row["phi"]),
        ): row
        for row in previous
    }

    for dataset_name, data_path in DATASETS.items():
        for memory_kb in MEMORY_BUDGETS_KB:
            for phi in PHI_VALUES:
                result = run_group(
                    dataset_name,
                    data_path,
                    memory_kb,
                    phi,
                )

                summary[
                    (dataset_name, memory_kb, phi)
                ] = result

                # 每完成一组实验立即保存汇总
                save_summary(list(summary.values()))

    print(
        f"\nDONE: {len(summary)}/135 groups.",
        flush=True,
    )


if __name__ == "__main__":
    main()
