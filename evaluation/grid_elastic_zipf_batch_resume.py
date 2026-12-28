#!/usr/bin/env python3
"""ElasticSketch runtime-batch exhaustive grid, historical CSV reuse and resume.
Run without --run to preview only. Uses existing hh_runner_batch.cpp unchanged.
"""
import argparse
import csv
import subprocess
from pathlib import Path
import math
from bisect import bisect_left
from collections import Counter

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / 'algorithms/Elasticsketch/ElasticSketchCode/src/CPU/demo'
SOURCE = DEMO / 'hh_runner_batch.cpp'
HASH_SOURCE = DEMO.parent / 'common/BOBHash32.cpp'
EXE = DEMO / 'hh_runner_batch.exe'
RESULTS = ROOT / 'results'
NEW_DIR = RESULTS / 'NEW_ZIPF_3LEVEL' / 'ElasticSketch'
DATASETS = {
    f'Zipf_{a}': ROOT / f'datasets/converted/zipf_{a}_2m.dat'
    for a in ('0.3', '0.5', '0.6', '0.9', '1.5', '2.1', '2.5', '3.0')
}
PHIS = (0.0001, 0.0002, 0.0005, 0.001)
LEVELS = (0.50, 0.70, 0.95)
OVERHEAD = 1092  # previous experimental logical-memory convention
BUDGET_BYTES = 65536


def candidates():
    for part_bytes in range(128, BUDGET_BYTES - (OVERHEAD - 4) + 1, 64):
        for bucket in range(1, part_bytes // 64):
            light = part_bytes - bucket * 64
            yield (bucket, light)


def _parse_existing(path, *, phi_expected=None):
    """读取已完成配置及其精度指标，用于断点续跑和最小内存搜索。"""

    with path.open(newline='', encoding='utf-8-sig') as f:
        reader = csv.DictReader(f)

        required = {
            'bucket_num', 'light_bytes', 'object_bytes',
            'precision', 'recall', 'f1',
            'insert_mpps', 'hh_query_ms'
        }

        missing = required - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"CSV 缺少字段: {path}, {missing}")

        if phi_expected is None and 'phi' not in reader.fieldnames:
            raise ValueError(f"CSV 缺少 phi 字段: {path}")

        for line_no, row in enumerate(reader, start=2):

            if not row or not row.get('bucket_num'):
                continue

            try:
                bucket = int(row['bucket_num'])
                light = int(row['light_bytes'])

                phi = (
                    float(row['phi'])
                    if phi_expected is None
                    else float(phi_expected)
                )

                memory = int(row['object_bytes'])
                precision = float(row['precision'])
                recall = float(row['recall'])

                expected_memory = (
                    bucket * 64 + light + OVERHEAD - 4
                )

                if bucket < 1 or light < 64 or light % 64 != 0:
                    raise ValueError("非法 Bucket 或 Light")

                if memory != expected_memory:
                    raise ValueError(
                        f"内存不一致: {memory} != {expected_memory}"
                    )

                if memory > BUDGET_BYTES:
                    raise ValueError("超过 64KB")

                if not math.isfinite(precision) or not math.isfinite(recall):
                    raise ValueError("Precision/Recall 非有限数")

                if not (0 <= precision <= 1 and 0 <= recall <= 1):
                    raise ValueError("Precision/Recall 超出 [0,1]")

                if not any(abs(phi - p) < 1e-9 for p in PHIS):
                    raise ValueError(f"未知阈值: {phi}")

            except (ValueError, TypeError, KeyError) as exc:
                raise ValueError(
                    f"无效 CSV 记录: {path}:{line_no}: {exc}"
                ) from exc

            yield {
                'phi': phi,
                'bucket_num': bucket,
                'light_bytes': light,
                'memory_bytes': memory,
                'precision': precision,
                'recall': recall,
                'f1': float(row['f1']),
                'insert_mpps': float(row['insert_mpps']),
                'hh_query_ms': float(row['hh_query_ms']),
            }

def completed_by_phi(dataset):
    # 每个 phi 保存已经完成的配置及其完整结果
    completed = {phi: {} for phi in PHIS}
    source_paths = []

    def add_row(row):
        phi = next(
            (p for p in PHIS if abs(row['phi'] - p) < 1e-9),
            None
        )

        if phi is None:
            return

        key = (row['bucket_num'], row['light_bytes'])

        if key in completed[phi]:
            old = completed[phi][key]

            # 同一配置的精度结果必须一致
            if (
                abs(old['precision'] - row['precision']) > 1e-6
                or abs(old['recall'] - row['recall']) > 1e-6
            ):
                raise ValueError(
                    f"重复配置结果不一致: {dataset}, phi={phi}, "
                    f"bucket={key[0]}, light={key[1]}"
                )

        completed[phi][key] = row

    # 历史结果：目前只检查符合新阈值的文件
    for phi in PHIS:
        filename = (
            f'GRID_ELASTIC_SHARED_{dataset}_'
            f'phi{phi}_seed13_results.csv'
        )

        for path in sorted(RESULTS.rglob(filename)):
            if NEW_DIR in path.parents:
                continue

            source_paths.append(path)

            for row in _parse_existing(
                path,
                phi_expected=phi
            ):
                add_row(row)

    # 新实验结果，支持断点续跑
    new_csv = NEW_DIR / f'{dataset}_batch_results.csv'

    if new_csv.exists():
        source_paths.append(new_csv)

        for row in _parse_existing(new_csv):
            add_row(row)

    return completed, source_paths, new_csv


def compile_runner():
    for path in (SOURCE, HASH_SOURCE):
        if not path.exists():
            raise FileNotFoundError(f'找不到源码: {path}')
    cmd = ['g++','-O2','-std=c++14','-march=native','-DELASTIC_SEED=13',
           '-o',str(EXE),str(SOURCE),str(HASH_SOURCE)]
    print('[COMPILE] ', ' '.join(cmd), flush=True)
    subprocess.run(cmd, cwd=DEMO, check=True)



def dataset_plan(dataset, run, query_repeats, max_new=0):
    completed, old_sources, new_csv = completed_by_phi(dataset)

    # Zipf 0.3、phi=0.001 没有真实高频项
    no_hh = {0.001} if dataset == 'Zipf_0.3' else set()
    active_phis = [p for p in PHIS if p not in no_hh]

    # 从已有记录中寻找各 phi 的高精度内存上界
    best95 = {}

    for phi in active_phis:
        valid = [
            row for row in completed[phi].values()
            if row['precision'] >= 0.95
            and row['recall'] >= 0.95
        ]

        if valid:
            best95[phi] = min(
                row['memory_bytes'] for row in valid
            )

    # 按实际内存升序排列所有合法配置
    configs = sorted(
        candidates(),
        key=lambda x: (
            x[0] * 64 + x[1] + OVERHEAD - 4,
            x[0],
            x[1]
        )
    )

    tasks = []
    skipped_existing = 0
    skipped_memory = 0

    for bucket, light in configs:
        memory = bucket * 64 + light + OVERHEAD - 4
        mask = 0

        for i, phi in enumerate(PHIS):
            if phi in no_hh:
                continue

            key = (bucket, light)

            # 已经测试过的配置直接复用
            if key in completed[phi]:
                skipped_existing += 1
                continue

            # 已有达标上界时，无需测试更大的内存
            if phi in best95 and memory >= best95[phi]:
                skipped_memory += 1
                continue

            mask |= (1 << i)

        if mask:
            tasks.append((bucket, light, mask))
        if max_new > 0:
           tasks = tasks[:max_new]
    print(f'\n========== {dataset} ==========', flush=True)
    print('合法参数组合:', len(configs), flush=True)
    print('需要新测试的组合:', len(tasks), flush=True)
    print('复用的历史来源:', len(old_sources), flush=True)
    print('已跳过历史记录:', skipped_existing, flush=True)
    print('已跳过超出达标上界的记录:', skipped_memory, flush=True)
    print('有效 phi:', active_phis, flush=True)

    for phi in active_phis:
        upper = best95.get(phi)
        print(
            f'phi={phi:.4f} '
            f'历史高精度上界='
            f'{upper / 1024:.3f}KB' if upper is not None
            else f'phi={phi:.4f} 历史高精度上界=未找到',
            flush=True
        )

    if not run:
        print('[PREVIEW] 仅预览，不运行实验', flush=True)
        return

    NEW_DIR.mkdir(parents=True, exist_ok=True)

    tasks_path = NEW_DIR / f'{dataset}_pending_tasks.csv'

    with tasks_path.open('w', newline='', encoding='utf-8') as f:
        writer = csv.writer(f)
        writer.writerow([
            'bucket_num', 'light_bytes', 'phi_mask'
        ])
        writer.writerows(tasks)

    if not tasks:
        print('[SKIP] 没有需要运行的新配置', flush=True)
        return

    data_path = DATASETS[dataset]

    if not data_path.is_file():
        raise FileNotFoundError(
            f'找不到数据集: {data_path}'
        )

    print(f'[RUN] {dataset}, tasks={len(tasks)}', flush=True)

    subprocess.run(
        [
            str(EXE),
            str(data_path),
            str(tasks_path),
            str(new_csv),
            str(query_repeats)
        ],
        cwd=DEMO,
        check=True
    )

    print(f'[DONE] {dataset}', flush=True)



def main():
    parser = argparse.ArgumentParser(description='ElasticSketch 64KB 运行时全网格；默认只预览；支持历史去重/断点续跑')
    parser.add_argument('--run', action='store_true', help='明确启动正式实验')
    parser.add_argument('--dataset', choices=list(DATASETS)+['all'], default='all')
    parser.add_argument('--query-repeats', type=int, default=1)
    parser.add_argument(
    '--max-new',
    type=int,
    default=0,
    help='最多运行多少个新配置，0表示不限制'
)
    args = parser.parse_args()
    if args.query_repeats < 1:
        parser.error('--query-repeats 必须 >= 1')
    selected = list(DATASETS) if args.dataset == 'all' else [args.dataset]
    if args.run:
        compile_runner()
    for dataset in selected:
        dataset_plan(dataset, args.run, args.query_repeats, args.max_new)
    write_three_levels_summary()

def write_three_levels_summary():
    """根据历史和新增结果，汇总三档精度的严格最小内存。"""

    NEW_DIR.mkdir(parents=True, exist_ok=True)

    output_path = NEW_DIR / "ElasticSketch_three_levels_summary.csv"

    fields = [
        "dataset", "phi", "level", "status",
        "memory_bytes", "memory_kb",
        "bucket_num", "light_bytes",
        "precision", "recall", "f1",
        "insert_mpps", "hh_query_ms",
        "tested_configs"
    ]

    # 全部合法配置，按实际内存排序
    legal_memories = sorted(
        64 * bucket + light + OVERHEAD - 4
        for bucket, light in candidates()
    )
    total_legal = len(legal_memories)

    summary = []

    for dataset in DATASETS:
        completed, _, _ = completed_by_phi(dataset)

        for phi in PHIS:
            # Zipf 0.3、phi=0.001 没有真实高频项
            if dataset == "Zipf_0.3" and phi == 0.001:
                for level in LEVELS:
                    summary.append({
                        "dataset": dataset,
                        "phi": f"{phi:.6f}",
                        "level": f"{level:.2f}",
                        "status": "NO_TRUE_HH"
                    })
                continue

            records = list(completed[phi].values())
            memories = sorted(r["memory_bytes"] for r in records)

            for level in LEVELS:
                valid = [
                    r for r in records
                    if r["precision"] >= level
                    and r["recall"] >= level
                ]

                if valid:
                    best = min(
                        valid,
                        key=lambda r: (
                            r["memory_bytes"],
                            r["bucket_num"],
                            r["light_bytes"]
                        )
                    )

                    # 所有更小内存的合法配置必须已经测试
                    required = bisect_left(
                        legal_memories, best["memory_bytes"]
                    )
                    tested_below = bisect_left(
                        memories, best["memory_bytes"]
                    )

                    status = (
                        "FOUND"
                        if tested_below == required
                        else "INCOMPLETE"
                    )

                    row = {
                        "dataset": dataset,
                        "phi": f"{phi:.6f}",
                        "level": f"{level:.2f}",
                        "status": status,
                        "memory_bytes": best["memory_bytes"],
                        "memory_kb": round(
                            best["memory_bytes"] / 1024, 6
                        ),
                        "bucket_num": best["bucket_num"],
                        "light_bytes": best["light_bytes"],
                        "precision": best["precision"],
                        "recall": best["recall"],
                        "f1": best["f1"],
                        "insert_mpps": best["insert_mpps"],
                        "hh_query_ms": best["hh_query_ms"],
                        "tested_configs": len(records)
                    }
                else:
                    status = (
                        "NOT_FOUND_WITHIN_64KB"
                        if len(records) == total_legal
                        else "INCOMPLETE"
                    )

                    row = {
                        "dataset": dataset,
                        "phi": f"{phi:.6f}",
                        "level": f"{level:.2f}",
                        "status": status,
                        "tested_configs": len(records)
                    }

                summary.append(row)

    with output_path.open(
        "w", newline="", encoding="utf-8"
    ) as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(summary)

    counts = Counter(r["status"] for r in summary)

    print(
        f"[SUMMARY] {len(summary)} rows -> {output_path.name}",
        flush=True
    )
    print("[STATUS]", dict(counts), flush=True)

if __name__ == '__main__':
    main()
