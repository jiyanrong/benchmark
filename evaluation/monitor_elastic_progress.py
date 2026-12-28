import csv
import os
import time
import statistics
from pathlib import Path
from datetime import datetime, timedelta

ROOT = Path.cwd()
RESULTS = ROOT / "results"
LOG = RESULTS / "elastic_15datasets_run.log"

NAMES = ["MAWI", "Synthetic", "WikiTalk", "Email"]
NAMES += [f"CAIDA_{i}" for i in range(11)]
PHIS = [0.001, 0.003, 0.005]

TOTAL_JOBS = len(NAMES) * len(PHIS)
SEED = 13

jobs = [
    (name, phi)
    for name in NAMES
    for phi in PHIS
]

def result_path(name, phi):
    return RESULTS / (
        f"GRID_ELASTIC_SHARED_{name}_phi{phi:g}"
        f"_seed{SEED}_results.csv"
    )

def count_rows(path):
    if not path.exists():
        return 0
    try:
        with path.open("r", encoding="utf-8-sig") as f:
            return max(0, sum(1 for _ in f) - 1)
    except (OSError, UnicodeError):
        return 0

def format_minutes(minutes):
    if minutes is None:
        return "正在估算"
    hours = int(minutes // 60)
    mins = int(minutes % 60)
    return f"{hours:.0f} 小时 {mins:.0f} 分钟"

start = LOG.stat().st_ctime if LOG.exists() else time.time()

while True:
    now = time.time()

    counts = [
        count_rows(result_path(name, phi))
        for name, phi in jobs
    ]

    # 主脚本顺序执行：进入下一组说明上一组已结束
    started = [i for i, n in enumerate(counts) if n > 0]
    active = max(started) if started else 0

    completed = active
    elapsed_minutes = max((now - start) / 60, 0.001)

    # 第一组尚未结束时，也给出粗略的总体预测。
    # 后续随着实际完成组数增加自动修正。
    if completed > 0:
        avg_minutes = elapsed_minutes / completed
    else:
        # 使用当前组已搜索的数量估算其总工作量。
        current_count = counts[active]
        if current_count > 0:
            current_minutes = elapsed_minutes
            assumed_total = max(current_count, 300)
            avg_minutes = (
                current_minutes * assumed_total / current_count
            )
        else:
            avg_minutes = None

    remaining = TOTAL_JOBS - completed

    if avg_minutes is not None:
        eta_minutes = avg_minutes * remaining
        finish = datetime.now() + timedelta(minutes=eta_minutes)
        speed = completed / elapsed_minutes if completed else 1 / avg_minutes
        eta_text = format_minutes(eta_minutes)
        finish_text = finish.strftime("%Y-%m-%d %H:%M:%S")
    else:
        speed = 0
        eta_text = "尚无测试记录"
        finish_text = "尚无法估算"

    latest_files = [
        result_path(name, phi)
        for name, phi in jobs
        if result_path(name, phi).exists()
    ]

    latest = (
        max(latest_files, key=lambda p: p.stat().st_mtime)
        if latest_files else None
    )

    os.system("cls")

    print("========== ElasticSketch Grid Search ==========")
    print(f"数据集数量：{len(NAMES)}")
    print("内存预算：16 / 32 / 64 KB")
    print("阈值：0.001 / 0.003 / 0.005")
    print()
    print(f"总任务组数：{TOTAL_JOBS}")
    print(f"已完成：{completed}")
    print(f"剩余：{remaining}")
    print(f"完成进度：{completed / TOTAL_JOBS * 100:.2f}%")
    print(f"监控运行时间：{elapsed_minutes:.2f} 分钟")
    print()
    print(f"任务速度：{speed:.3f} 组/分钟")
    print(f"预计剩余时间：{eta_text}")
    print(f"预计完成时间：{finish_text}")
    print()
    print("当前实验：")
    print(f"{jobs[active][0]}  phi={jobs[active][1]}")
    print(f"已记录参数组合：{counts[active]}")
    print()
    print("最近更新的结果文件：")

    if latest:
        print(latest.name)
        print(
            "最近更新时间：",
            datetime.fromtimestamp(
                latest.stat().st_mtime
            ).strftime("%H:%M:%S")
        )
    else:
        print("暂无结果文件")

    print("================================================")
    print("每15秒刷新；Ctrl+C结束监控，不影响实验。")
    print("注意：预计剩余时间为动态粗略估算。")

    time.sleep(15)
