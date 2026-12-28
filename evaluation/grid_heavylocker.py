
import argparse
import csv
import math
import subprocess
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

EXE = (
    ROOT
    / "algorithms"
    / "HeavyLocker"
    / "HeavyLocker-HeavyLockerSketch-74499f2"
    / "hh_runner.exe"
)

RESULT_DIR = ROOT / "results" / "HeavyLocker" / "Grid"
RESULT_DIR.mkdir(parents=True, exist_ok=True)

LOG_FILE = RESULT_DIR / "GRID_HEAVYLOCKER_seed13_run.log"

DATASETS = {
    "Zipf_0.7": ROOT / "datasets/converted/zipf_0.7_2m.dat",
    "Zipf_1.5": ROOT / "datasets/converted/zipf_1.5_2m.dat",
    "Zipf_3.0": ROOT / "datasets/converted/zipf_3.0_2m.dat",
    "Zipf_5.0": ROOT / "datasets/converted/zipf_5.0_2m.dat",
}


MEMORY_BUDGETS_KB = [16, 32, 64]
PHI_VALUES = [0.001, 0.003, 0.005]

SEED = 13
DEPTH = 6
HASHNUM = 1
LOCK_THRE = 0.5

# 来自本机实际测试：
# sizeof(bucket_t)=728
# GetMemoryBytes(10 buckets)=7388
BUCKET_BYTES = 728
FIXED_BYTES = 7388 - 10 * 728

FIELDS = [
    "dataset",
    "memory_kb",
    "phi",
    "seed",
    "bucket_num",
    "depth",
    "hashnum",
    "lock_thre",
    "memory_bytes",
    "total_records",
    "threshold",
    "trueHH",
    "findHH",
    "right_in_find",
    "precision",
    "recall",
    "F1",
    "AAE",
    "ARE",
    "insert_mpps",
    "hh_query_ms",
]


def log(message):
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{stamp}] {message}"
    print(line, flush=True)

    with LOG_FILE.open("a", encoding="utf-8") as f:
        f.write(line + "\n")


def max_buckets(memory_kb):
    budget = memory_kb * 1024
    return max(0, (budget - FIXED_BYTES) // BUCKET_BYTES)


def load_ground_truth(path):
    counts = Counter()
    total = 0

    with path.open("rb") as f:
        while True:
            chunk = f.read(13 * 100000)
            if not chunk:
                break

            if len(chunk) % 13 != 0:
                raise ValueError(
                    f"Dataset has incomplete records: {path}"
                )

            for i in range(0, len(chunk), 13):
                key = int.from_bytes(
                    chunk[i:i + 4],
                    byteorder="little",
                    signed=False,
                )
                counts[key] += 1
                total += 1

    return counts, total


def parse_runner_output(stdout, stderr):
    candidates = {}
    metadata = {}

    for line in stdout.splitlines():
        parts = line.strip().split()
        if not parts:
            continue

        if len(parts) != 2:
            raise ValueError(
                f"Invalid candidate output: {line}"
            )

        key = int(parts[0])
        frequency = int(parts[1])

        # 如果出现重复候选，保留较大估计值。
        # 正式实验前仍需核查重复项原因。
        candidates[key] = max(
            candidates.get(key, 0),
            frequency,
        )

    for line in stderr.splitlines():
        if "=" in line:
            name, value = line.strip().split("=", 1)
            metadata[name] = value

    required = [
        "MEMORY_BYTES",
        "TOTAL_RECORDS",
        "INSERT_MPPS",
        "HH_QUERY_MS",
    ]

    for name in required:
        if name not in metadata:
            raise ValueError(
                f"Missing runner metadata: {name}\n{stderr}"
            )

    return candidates, metadata


def calculate_metrics(truth, candidates, threshold):
    true_hh = {
        key
        for key, frequency in truth.items()
        if frequency >= threshold
    }

    predicted = set(candidates)
    correct = true_hh & predicted

    precision = (
        len(correct) / len(predicted)
        if predicted else 0.0
    )

    recall = (
    len(correct) / len(true_hh)
    if true_hh else 0.0
)

    f1 = (
        2 * precision * recall / (precision + recall)
        if precision + recall > 0 else 0.0
    )

    if correct:
        absolute_errors = [
            abs(candidates[key] - truth[key])
            for key in correct
        ]

        relative_errors = [
            abs(candidates[key] - truth[key]) / truth[key]
            for key in correct
        ]

        aae = sum(absolute_errors) / len(correct)
        are = sum(relative_errors) / len(correct)
    else:
        aae = None
        are = None

    return {
        "trueHH": len(true_hh),
        "findHH": len(predicted),
        "right_in_find": len(correct),
        "precision": precision,
        "recall": recall,
        "F1": f1,
        "AAE": aae,
        "ARE": are,
    }


def csv_path(dataset, memory_kb, phi):
    return RESULT_DIR / (
        f"GRID_HEAVYLOCKER_{dataset}_"
        f"{memory_kb}KB_phi{phi}_seed{SEED}_results.csv"
    )


def load_completed(path):
    completed = set()

    if not path.exists():
        return completed

    with path.open(
        "r", newline="", encoding="utf-8-sig"
    ) as f:
        for row in csv.DictReader(f):
            completed.add(int(row["bucket_num"]))

    return completed


def append_result(path, row):
    new_file = (
        not path.exists() or path.stat().st_size == 0
    )

    with path.open(
        "a", newline="", encoding="utf-8"
    ) as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)

        if new_file:
            writer.writeheader()

        writer.writerow(row)
        f.flush()


def run_trial(
    data_path,
    truth,
    total,
    dataset,
    memory_kb,
    phi,
    bucket_num,
):
    threshold = max(1, math.ceil(total * phi))

    command = [
        str(EXE),
        str(data_path),
        str(threshold),
        str(bucket_num),
        str(phi),
    ]

    process = subprocess.run(
        command,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )

    if process.returncode != 0:
        raise RuntimeError(
            f"Runner failed with code {process.returncode}\n"
            f"{process.stderr}"
        )

    candidates, metadata = parse_runner_output(
        process.stdout,
        process.stderr,
    )

    memory_bytes = int(metadata["MEMORY_BYTES"])
    reported_total = int(metadata["TOTAL_RECORDS"])

    if reported_total != total:
        raise ValueError(
            f"Record count mismatch: "
            f"Python={total}, Runner={reported_total}"
        )

    if memory_bytes > memory_kb * 1024:
        raise ValueError(
            f"Memory budget exceeded: "
            f"{memory_bytes} > {memory_kb * 1024}"
        )

    metrics = calculate_metrics(
        truth, candidates, threshold
    )

    row = {
        "dataset": dataset,
        "memory_kb": memory_kb,
        "phi": phi,
        "seed": SEED,
        "bucket_num": bucket_num,
        "depth": DEPTH,
        "hashnum": HASHNUM,
        "lock_thre": LOCK_THRE,
        "memory_bytes": memory_bytes,
        "total_records": total,
        "threshold": threshold,
        **metrics,
        "insert_mpps": float(metadata["INSERT_MPPS"]),
        "hh_query_ms": float(metadata["HH_QUERY_MS"]),
    }

    return row


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--limit",
        type=int,
        default=0,
        help="Maximum number of NEW trials; 0 means unlimited",
    )

    args = parser.parse_args()

    if not EXE.exists():
        raise FileNotFoundError(EXE)

    expected = (
        len(DATASETS)
        * len(PHI_VALUES)
        * sum(max_buckets(m) for m in MEMORY_BUDGETS_KB)
    )

    log(
        f"GRID HEAVYLOCKER START "
        f"datasets={len(DATASETS)} "
        f"expected_trials={expected} "
        f"seed={SEED}"
    )

    new_trials = 0

    for dataset, data_path in DATASETS.items():
        if not data_path.exists():
            raise FileNotFoundError(data_path)

        truth, total = load_ground_truth(data_path)

        log(
            f"GROUND TRUTH COMPUTED "
            f"dataset={dataset} total={total}"
        )

        for memory_kb in MEMORY_BUDGETS_KB:
            maximum = max_buckets(memory_kb)

            for phi in PHI_VALUES:
                output = csv_path(
                    dataset, memory_kb, phi
                )

                completed = load_completed(output)

                log(
                    f"START dataset={dataset} "
                    f"memory={memory_kb}KB "
                    f"phi={phi} "
                    f"completed={len(completed)}/{maximum}"
                )

                for bucket_num in range(1, maximum + 1):
                    if bucket_num in completed:
                        continue

                    try:
                        row = run_trial(
                            data_path,
                            truth,
                            total,
                            dataset,
                            memory_kb,
                            phi,
                            bucket_num,
                        )
                    except subprocess.TimeoutExpired:
                        log(
                            f"TIMEOUT dataset={dataset} "
                            f"memory={memory_kb}KB "
                            f"phi={phi} "
                            f"bucket={bucket_num}"
                        )
                        continue

                    append_result(output, row)
                    new_trials += 1

                    if new_trials % 50 == 0:
                        log(
                            f"PROGRESS new_trials={new_trials} "
                            f"dataset={dataset} "
                            f"memory={memory_kb}KB "
                            f"phi={phi} bucket={bucket_num}"
                        )

                    if args.limit > 0 and new_trials >= args.limit:
                        log(
                            f"STOPPED BY LIMIT "
                            f"new_trials={new_trials}"
                        )
                        return

                log(
                    f"DONE dataset={dataset} "
                    f"memory={memory_kb}KB phi={phi}"
                )

    log(f"GRID HEAVYLOCKER FINISHED new_trials={new_trials}")


if __name__ == "__main__":
    main()
