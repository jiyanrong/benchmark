import csv
import os
import sys
import time
from pathlib import Path
from datetime import datetime, timedelta
from statistics import median

ROOT = Path.cwd()
sys.path.insert(0, str(ROOT / "evaluation"))
import grid_elastic_15datasets as config

RESULTS = ROOT / "results"
LOG = RESULTS / "elastic_15datasets_run.log"
PHIS = [0.001, 0.003, 0.005]
SEED = 13

jobs = []
for name, path in config.DATASETS.items():
    records = path.stat().st_size / 13
    # 包含固定编译成本和随记录数增加的运行成本
    weight = 0.3 + 0.7 * records / 2_000_000
    for phi in PHIS:
        jobs.append({
            "name": name,
            "phi": phi,
            "weight": weight,
            "path": RESULTS / f"GRID_ELASTIC_SHARED_{name}_phi{phi:g}_seed{SEED}_results.csv",
        })

start = LOG.stat().st_ctime if LOG.exists() else time.time()
history = []

def read_rows(path):
    if not path.exists():
        return 0
    try:
        with path.open("r", encoding="utf-8-sig", errors="replace") as f:
            return max(0, sum(1 for _ in f) - 1)
    except OSError:
        return 0

def fmt(seconds):
    seconds = max(0, int(seconds))
    days, remain = divmod(seconds, 86400)
    hours, remain = divmod(remain, 3600)
    minutes, secs = divmod(remain, 60)
    return f"{days}天 {hours}小时 {minutes}分 {secs}秒"

while True:
    now = time.time()
    rows = [read_rows(j["path"]) for j in jobs]

    # 按主脚本执行顺序判断当前工作组。
    # 已经开始下一组，则上一组视为完成。
    started_indices = [i for i, n in enumerate(rows) if n > 0]

    if started_indices:
        active = max(started_indices)
        done = active
    else:
        active = 0
        done = 0

    # 依据已完成组的搜索组合数量修正工作量预测。
    completed_counts = [rows[i] for i in range(done) if rows[i] > 0]
    global_prediction = median(completed_counts) if completed_counts else 300

    def predicted_count(i):
        phi = jobs[i]["phi"]
        matching = [
            rows[k] for k in range(done)
            if rows[k] > 0 and jobs[k]["phi"] == phi
        ]
        return median(matching) if matching else global_prediction

    observed_units = sum(
        rows[i] * jobs[i]["weight"]
        for i in range(len(jobs))
    )

    history.append((now, observed_units))
    history = [
        entry for entry in history
        if now - entry[0] <= 180
    ]

    speed = 0.0
    if len(history) >= 2:
        dt = now - history[0][0]
        if dt > 0:
            speed = max(
                0, (observed_units - history[0][1]) / dt
            )

    # 启动监控时已经有 CSV，就利用从实验启动到现在的平均速度。
    if speed <= 0 and observed_units > 0:
        elapsed = max(1, now - start)
        speed = observed_units / elapsed

    remaining_units = 0.0
    for i in range(active, len(jobs)):
        expected = predicted_count(i)

        # 当前组可能比历史组难，不能预测已完成的工作消失
        if i == active:
            expected = max(expected, rows[i])
            expected -= rows[i]

        remaining_units += expected * jobs[i]["weight"]

    os.system("cls" if os.name == "nt" else "clear")

    print("========== ElasticSketch 整体任务 ETA ==========")
    print(f"当前时间       : {datetime.now():%Y-%m-%d %H:%M:%S}")
    print(f"总任务数       : {len(jobs)}")
    print(f"已进入任务位置 : {active + 1} / {len(jobs)}")
    print(f"已完成任务数   : {done} / {len(jobs)}（按文件顺序推断）")
    print(f"当前数据集     : {jobs[active]['name']}")
    print(f"当前阈值       : {jobs[active]['phi']}")
    print(f"当前组参数数量 : {rows[active]}")
    print(f"全部已记录组合 : {sum(rows)}")
    print(f"已运行时间     : {fmt(now - start)}")
    print()

    print("========== 整个任务的时间预测 ==========")
    if speed > 0:
        eta = remaining_units / speed
        finish = datetime.now() + timedelta(seconds=eta)
        print(f"预计剩余时间   : {fmt(eta)}")
        print(f"预计完成时间   : {finish:%Y-%m-%d %H:%M:%S}")
        print(f"当前搜索速度   : {speed:.2f} 加权组合/秒")
    else:
        print("预计剩余时间   : 尚无参数写入，无法校准运行速度")

    print(f"预计每组组合数 : {global_prediction:.0f}（动态调整）")
    print(f"预测依据组数   : {len(completed_counts)}")
    print()
    print("注意：当前ETA是整个45组任务的动态估计，不是完成保证。")
    print("早期预测不确定性很大；遇到难以达标的数据集会继续修正。")
    print("按 Ctrl+C 结束监控，不影响主实验。")

    time.sleep(15)
