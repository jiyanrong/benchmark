
import argparse
import csv
import math
import subprocess
import time
from pathlib import Path

from grid_elastic import (
    ROOT,
    DATASETS,
    MEMORY_BUDGETS_KB,
    PHI_VALUES,
    calculate_ground_truth,
    calculate_metrics,
)

# WavingSketch<8,1,4>
SEED = 13
MAX_BUCKETS = {
    16: 238,
    32: 479,
    64: 961,
}

WAVING_DIR = (
    ROOT / "algorithms" / "WavingSketch" / "Waving-Sketch-master"
)

EXE = WAVING_DIR / "hh_runner.exe"
RESULT_DIR = ROOT / "results" / "WavingSketch" / "Grid"
LOG_FILE = RESULT_DIR / "GRID_WAVING_seed13_run.log"

FIELDS = [
    "dataset",
    "memory_kb",
    "phi",
    "seed",
    "bucket_num",
    "memory_bytes",
    "total_records",
    "true_hh",
    "predicted_hh",
    "correct_hh",
    "precision",
    "recall",
    "f1",
    "aae",
    "are",
    "insert_mpps",
    "hh_query_ms",
]


def log(message):
    timestamp = time.strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{timestamp}] {message}"
    print(line, flush=True)

    with LOG_FILE.open("a", encoding="utf-8") as f:
        f.write(line + "\n")


def result_path(dataset, memory_kb, phi):
    return RESULT_DIR / (
        f"GRID_WAVING_{dataset}_{memory_kb}KB_"
        f"phi{phi}_seed{SEED}_results.csv"
    )


def load_completed(path):
    completed = set()

    if not path.exists():
        return completed

    with path.open("r", newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)

        required = {"bucket_num", "memory_bytes", "f1"}
        if not required.issubset(reader.fieldnames or []):
            raise RuntimeError(f"Invalid CSV header: {path}")

        for row in reader:
            if not row.get("bucket_num"):
                continue

            bucket = int(row["bucket_num"])

            # Reject incomplete saved results.
            if not row.get("memory_bytes") or not row.get("f1"):
                continue

            completed.add(bucket)

    return completed


def run_waving(data_path, threshold, bucket_num):
    cmd = [
        str(EXE),
        str(data_path),
        str(threshold),
        str(bucket_num),
    ]

    result = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=300,
        check=True,
        cwd=WAVING_DIR,
    )

    estimated = {}

    # stdout: each line is "key frequency"
    for line in result.stdout.splitlines():
        line = line.strip()
        if not line:
            continue

        parts = line.split()

        if len(parts) != 2:
            raise RuntimeError(
                f"Invalid WavingSketch output: {line}"
            )

        key = int(parts[0])
        freq = int(parts[1])

        if key in estimated:
            raise RuntimeError(
                f"Duplicate candidate key: {key}"
            )

        estimated[key] = freq

    # stderr: performance and memory metrics
    info = {}

    for line in result.stderr.splitlines():
        line = line.strip()

        if "=" not in line:
            continue

        name, value = line.split("=", 1)
        info[name] = value

    required = [
        "BUCKET_NUM",
        "MEMORY_BYTES",
        "TOTAL_RECORDS",
        "INSERT_MPPS",
        "HH_QUERY_MS",
    ]

    missing = [name for name in required if name not in info]

    if missing:
        raise RuntimeError(
            f"Missing runner metrics: {missing}\n"
            f"stderr: {result.stderr}"
        )

    if int(info["BUCKET_NUM"]) != bucket_num:
        raise RuntimeError("Bucket number mismatch")

    metrics = {
        "memory_bytes": int(info["MEMORY_BYTES"]),
        "total_records": int(info["TOTAL_RECORDS"]),
        "insert_mpps": float(info["INSERT_MPPS"]),
        "hh_query_ms": float(info["HH_QUERY_MS"]),
    }

    return estimated, metrics


def run_group(dataset, data_path, memory_kb, phi, limit_state):
    path = result_path(dataset, memory_kb, phi)

    completed = load_completed(path)
    max_bucket = MAX_BUCKETS[memory_kb]

    counts, total, threshold, true_hh = (
        calculate_ground_truth(data_path, phi)
    )

    budget_bytes = memory_kb * 1024

    if threshold <= 0:
        raise RuntimeError("HH threshold must be positive")

    if not path.exists():
        with path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=FIELDS)
            writer.writeheader()

    log(
        f"START dataset={dataset} memory={memory_kb}KB "
        f"phi={phi} threshold={threshold} "
        f"completed={len(completed)}/{max_bucket}"
    )

    failures = 0

    with path.open(
        "a", newline="", encoding="utf-8", buffering=1
    ) as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)

        for bucket_num in range(1, max_bucket + 1):
            if bucket_num in completed:
                continue

            if (
                limit_state["limit"] is not None
                and limit_state["new"] >= limit_state["limit"]
            ):
                return False

            try:
                estimated, perf = run_waving(
                    data_path,
                    threshold,
                    bucket_num,
                )

                if perf["memory_bytes"] > budget_bytes:
                    raise RuntimeError(
                        "Memory budget exceeded: "
                        f"{perf['memory_bytes']} > {budget_bytes}"
                    )

                if perf["total_records"] != total:
                    raise RuntimeError(
                        "Record count mismatch: "
                        f"{perf['total_records']} != {total}"
                    )

                metrics = calculate_metrics(
                    estimated, counts, true_hh
                )

                correct_hh = (
                    set(estimated.keys()) & true_hh
                )

                row = {
                    "dataset": dataset,
                    "memory_kb": memory_kb,
                    "phi": phi,
                    "seed": SEED,
                    "bucket_num": bucket_num,
                    "memory_bytes": perf["memory_bytes"],
                    "total_records": total,
                    "true_hh": len(true_hh),
                    "predicted_hh": len(estimated),
                    "correct_hh": len(correct_hh),
                    "precision": metrics["precision"],
                    "recall": metrics["recall"],
                    "f1": metrics["f1"],
                    "aae": metrics["aae"],
                    "are": metrics["are"],
                    "insert_mpps": perf["insert_mpps"],
                    "hh_query_ms": perf["hh_query_ms"],
                }

                writer.writerow(row)
                f.flush()

                completed.add(bucket_num)
                limit_state["new"] += 1

                if (
                    bucket_num % 25 == 0
                    or bucket_num == max_bucket
                ):
                    log(
                        f"PROGRESS {dataset} {memory_kb}KB "
                        f"phi={phi} bucket={bucket_num}/{max_bucket} "
                        f"saved={len(completed)} "
                        f"F1={metrics['f1']:.6f}"
                    )

            except subprocess.TimeoutExpired:
                failures += 1
                log(
                    f"TIMEOUT dataset={dataset} "
                    f"memory={memory_kb}KB phi={phi} "
                    f"bucket={bucket_num}"
                )

            except Exception as exc:
                failures += 1
                log(
                    f"ERROR dataset={dataset} "
                    f"memory={memory_kb}KB phi={phi} "
                    f"bucket={bucket_num}: {exc}"
                )

                # Stop on unexpected errors to avoid silently
                # generating large amounts of invalid results.
                raise

    log(
        f"GROUP_END dataset={dataset} "
        f"memory={memory_kb}KB phi={phi} "
        f"saved={len(completed)}/{max_bucket} "
        f"timeouts={failures}"
    )

    return True


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Maximum number of new trials in this run",
    )
    args = parser.parse_args()

    RESULT_DIR.mkdir(parents=True, exist_ok=True)

    if not EXE.is_file():
        raise FileNotFoundError(
            f"WavingSketch runner not found: {EXE}"
        )

    expected_total = (
        len(DATASETS)
        * len(PHI_VALUES)
        * sum(MAX_BUCKETS.values())
    )

    log(
        f"GRID WAVING START datasets={len(DATASETS)} "
        f"expected_trials={expected_total} seed={SEED}"
    )

    limit_state = {
        "limit": args.limit,
        "new": 0,
    }

    for dataset, data_path in DATASETS.items():
        if not Path(data_path).is_file():
            raise FileNotFoundError(data_path)

        for memory_kb in MEMORY_BUDGETS_KB:
            for phi in PHI_VALUES:
                finished = run_group(
                    dataset,
                    data_path,
                    memory_kb,
                    phi,
                    limit_state,
                )

                if not finished:
                    log(
                        f"STOPPED BY LIMIT "
                        f"new_trials={limit_state['new']}"
                    )
                    return

    log(
        f"GRID WAVING FINISHED "
        f"new_trials={limit_state['new']}"
    )


if __name__ == "__main__":
    main()
