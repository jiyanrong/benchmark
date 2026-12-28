import csv
from pathlib import Path
from collections import Counter, defaultdict

ROOT = Path.cwd()
RESULTS = ROOT / "results"

DATASETS = [f"CAIDA_{i}" for i in range(11)]
DATASETS += ["MAWI", "Synthetic", "WikiTalk", "Email"]

PHIS = [0.001, 0.003, 0.005]
BUDGETS = [16, 32, 64]

METHODS = [
    "WavingSketch",
    "HeavyLocker",
    "ElasticSketch",
    "SpaceSaving",
]

def ss_bytes(k):
    slots = 10 + (4 * k // 3)
    return 24 + 32 + 32*k + 32*k + 16*slots

def files_for(dataset, phi, method):
    patterns = []

    if method == "ElasticSketch":
        patterns.append(
            f"GRID_ELASTIC_SHARED_{dataset}_phi{phi:g}_seed13_results.csv"
        )
    else:
        for budget in BUDGETS:
            if method == "WavingSketch":
                name = f"GRID_WAVING_{dataset}_{budget}KB_phi{phi:g}_seed13_results.csv"
            elif method == "HeavyLocker":
                name = f"GRID_HEAVYLOCKER_{dataset}_{budget}KB_phi{phi:g}_seed13_results.csv"
            else:
                name = f"GRID_SS_{dataset}_{budget}KB_phi{phi:g}_results.csv"

            patterns.append(name)

    paths = []
    for pattern in patterns:
        if method == "WavingSketch":
            matches = list((RESULTS / "WavingSketch" / "Grid").glob(pattern))
        elif method == "HeavyLocker":
            matches = list((RESULTS / "HeavyLocker" / "Grid").glob(pattern))
        elif method == "ElasticSketch":
            matches = list(RESULTS.glob(pattern))
        else:
            matches = [
                p for p in RESULTS.rglob(pattern)
                if "Grid_old_timing" not in p.parts
            ]
        if not matches:
            raise FileNotFoundError(
                f"缺少 {method} 结果：{pattern}"
            )
        if len(matches) > 1:
            raise RuntimeError(
                f"存在重复结果文件：{pattern}\n{matches}"
            )
        paths.extend(matches)

    return paths

def candidates_for(dataset, phi, method):
    output = []
    paths = files_for(dataset, phi, method)

    for path in paths:
        with path.open(
            newline="", encoding="utf-8-sig"
        ) as f:
            reader = csv.DictReader(f)

            for row in reader:
                try:
                    f1_text = row.get("f1") or row.get("F1")
                    are_text = row.get("are") or row.get("ARE")

                    f1 = float(f1_text)
                    are = float(are_text)

                    if not (f1 >= 0.90 and are <= 0.05):
                        continue

                    if method == "ElasticSketch":
                        mem = int(float(row["object_bytes"])) + 4

                    elif method == "SpaceSaving":
                        mem = ss_bytes(int(row["k"]))

                    else:
                        mem = int(float(row["memory_bytes"]))

                    if mem <= 0:
                        continue

                    output.append({
                        "sketch": method,
                        "memory_bytes": mem,
                        "f1": f1,
                        "are": are,
                        "source_file": path.name,
                        "bucket_num": row.get("bucket_num", ""),
                        "light_bytes": row.get("light_bytes", ""),
                        "k": row.get("k", ""),
                    })

                except (ValueError, TypeError, KeyError):
                    continue

    return output

def best_candidate(candidates, budget):
    eligible = [
        c for c in candidates
        if c["memory_bytes"] <= budget * 1024
    ]

    if not eligible:
        return None

    return min(
        eligible,
        key=lambda c: (
            c["memory_bytes"],
            -c["f1"],
            c["are"]
        )
    )

rows = []
details = []
changes = []

for dataset in DATASETS:
    for phi in PHIS:
        method_candidates = {}

        for method in METHODS:
            method_candidates[method] = candidates_for(
                dataset, phi, method
            )

        for budget in BUDGETS:
            best_by_method = {}

            for method in METHODS:
                best_by_method[method] = best_candidate(
                    method_candidates[method], budget
                )

            eligible = [
                c for c in best_by_method.values()
                if c is not None
            ]

            if not eligible:
                raise RuntimeError(
                    f"没有合格 Sketch：{dataset}, "
                    f"phi={phi}, budget={budget}"
                )

            ranked = sorted(
                eligible,
                key=lambda c: (
                    c["memory_bytes"],
                    -c["f1"],
                    c["are"]
                )
            )

            winner = ranked[0]
            runner = ranked[1] if len(ranked) > 1 else None

            record = {
                "dataset": dataset,
                "phi": phi,
                "budget_kb": budget,
                "winner": winner["sketch"],
                "memory_bytes": winner["memory_bytes"],
                "memory_kb": round(
                    winner["memory_bytes"] / 1024, 6
                ),
                "f1": round(winner["f1"], 6),
                "are": round(winner["are"], 6),
                "runner_up": runner["sketch"] if runner else "",
                "runner_memory_bytes":
                    runner["memory_bytes"] if runner else "",
                "memory_saved_bytes":
                    runner["memory_bytes"] -
                    winner["memory_bytes"] if runner else "",
            }

            rows.append(record)

            detail = dict(record)

            for method in METHODS:
                c = best_by_method[method]
                detail[f"{method}_memory_bytes"] = (
                    c["memory_bytes"] if c else ""
                )
                detail[f"{method}_f1"] = (
                    round(c["f1"], 6) if c else ""
                )
                detail[f"{method}_are"] = (
                    round(c["are"], 6) if c else ""
                )
                detail[f"{method}_source"] = (
                    c["source_file"] if c else ""
                )
                detail[f"{method}_bucket_num"] = (
                    c["bucket_num"] if c else ""
                )
                detail[f"{method}_light_bytes"] = (
                    c["light_bytes"] if c else ""
                )

            details.append(detail)

def save_csv(path, data):
    with path.open(
        "w", newline="", encoding="utf-8-sig"
    ) as f:
        writer = csv.DictWriter(
            f, fieldnames=list(data[0].keys())
        )
        writer.writeheader()
        writer.writerows(data)

save_csv(
    RESULTS / "MAIN_15_SKETCH_WINNERS_UPDATED.csv",
    rows
)

save_csv(
    RESULTS / "MAIN_15_SKETCH_DETAILS_UPDATED.csv",
    details
)

print()
print("========== 新 ElasticSketch 参与后的最终排名 ==========")

counts = Counter(r["winner"] for r in rows)

for method in METHODS:
    count = counts[method]
    print(
        f"{method:15} "
        f"{count:3} / {len(rows)} "
        f"({count / len(rows) * 100:.2f}%)"
    )

print()
print("========== 各数据集胜出次数 ==========")

for dataset in DATASETS:
    subset = [r for r in rows if r["dataset"] == dataset]
    c = Counter(r["winner"] for r in subset)

    text = ", ".join(
        f"{method}={c[method]}"
        for method in METHODS
        if c[method] > 0
    )

    print(f"{dataset:12} {text}")

print()
print("========== 不同阈值下的排名 ==========")

for phi in PHIS:
    subset = [r for r in rows if r["phi"] == phi]
    c = Counter(r["winner"] for r in subset)

    print(
        f"phi={phi}: " +
        ", ".join(
            f"{method}={c[method]}"
            for method in METHODS
        )
    )

print()
print("========== 新 ElasticSketch 获胜情况 ==========")

elastic_wins = [
    r for r in rows
    if r["winner"] == "ElasticSketch"
]

if elastic_wins:
    for r in elastic_wins:
        print(
            f"{r['dataset']} "
            f"phi={r['phi']} "
            f"budget={r['budget_kb']}KB "
            f"memory={r['memory_bytes']}B"
        )
else:
    print("ElasticSketch 仍未成为任何环境的最佳 Sketch")

print()
print("========== 输出文件 ==========")
print("results/MAIN_15_SKETCH_WINNERS_UPDATED.csv")
print("results/MAIN_15_SKETCH_DETAILS_UPDATED.csv")

