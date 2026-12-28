import csv
import re
from pathlib import Path

ROOT = Path.cwd()
RESULTS = ROOT / "results"
DATASETS = ["Zipf_0.7", "Zipf_1.5", "Zipf_3.0", "Zipf_5.0"]
PHIS = [0.001, 0.003, 0.005]
BUDGETS = [16, 32, 64]

def ss_bytes(k):
    slots = 10 + (4 * k // 3)
    return 24 + 32 + 32*k + 32*k + 16*slots

def read_candidates(pattern, method):
    output = []
    for path in RESULTS.rglob(pattern):
        with path.open(newline="", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                try:
                    f1 = float(r["F1"] if method == "HeavyLocker" else r["f1"])
                    are = float(r["ARE"] if method == "HeavyLocker" else r["are"])
                    if f1 < 0.90 or are > 0.05:
                        continue

                    if method == "ElasticSketch":
                        mem = int(r["object_bytes"]) + 4
                    elif method == "SpaceSaving":
                        mem = ss_bytes(int(r["k"]))
                    else:
                        mem = int(r["memory_bytes"])

                    output.append({
                        "sketch": method,
                        "memory_bytes": mem,
                        "f1": f1,
                        "are": are,
                    })
                except (ValueError, KeyError, TypeError):
                    continue
    return output

rows = []

for ds in DATASETS:
    for phi in PHIS:
        candidates = []

        candidates += read_candidates(
            f"GRID_ELASTIC_SHARED_{ds}_phi{phi}_seed13_results.csv",
            "ElasticSketch"
        )

        for budget in BUDGETS:
            candidates += read_candidates(
                f"GRID_WAVING_{ds}_{budget}KB_phi{phi}_seed13_results.csv",
                "WavingSketch"
            )
            candidates += read_candidates(
                f"GRID_HEAVYLOCKER_{ds}_{budget}KB_phi{phi}_seed13_results.csv",
                "HeavyLocker"
            )
            candidates += read_candidates(
                f"GRID_SS_{ds}_{budget}KB_phi{phi}_results.csv",
                "SpaceSaving"
            )

        for budget in BUDGETS:
            eligible = [
                c for c in candidates
                if c["memory_bytes"] <= budget * 1024
            ]
            if not eligible:
                rows.append({
                    "dataset": ds,
                    "phi": phi,
                    "budget_kb": budget,
                    "winner": "None",
                    "memory_bytes": "",
                    "f1": "",
                    "are": "",
                })
                continue

            best = min(
                eligible,
                key=lambda x: (
                    x["memory_bytes"],
                    -x["f1"],
                    x["are"]
                )
            )

            rows.append({
                "dataset": ds,
                "phi": phi,
                "budget_kb": budget,
                "winner": best["sketch"],
                "memory_bytes": best["memory_bytes"],
                "f1": round(best["f1"], 6),
                "are": round(best["are"], 6),
            })

output = RESULTS / "ZIPF_FOUR_SKETCH_WINNERS_UPDATED.csv"

with output.open("w", newline="", encoding="utf-8-sig") as f:
    writer = csv.DictWriter(f, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)

print("\n========== 最佳 Sketch 统计 ==========")
from collections import Counter
counts = Counter(r["winner"] for r in rows)
for method, count in counts.most_common():
    print(f"{method}: {count} / {len(rows)}")

print("\n========== 36 组最佳结果 ==========")
for r in rows:
    print(
        f"{r['dataset']:10} phi={r['phi']:<6} "
        f"budget={r['budget_kb']:2}KB "
        f"winner={r['winner']:15} "
        f"memory={str(r['memory_bytes']):>6} B"
    )

print("\n结果文件:", output)
