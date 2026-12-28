"""Analyze 13-byte HH trace files, with a little-endian 4-byte key per record.

Run from any directory:
    python evaluation/dataset_distribution_analysis.py

Requires: numpy, matplotlib. Does not write to or modify any input .dat file.
"""
from __future__ import annotations

import csv
import math
import time
from collections import Counter
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'results' / 'Dataset_Analysis'
PHIS = (0.001, 0.003, 0.005)
CHUNK_RECORDS = 500_000
RECORD_BYTES = 13

# Adjust these paths if your real filenames differ.
DATASETS = {
    'MAWI': ROOT / 'datasets/converted/MAWI.dat',
    'Synthetic': ROOT / 'datasets/converted/syn.dat',
    'WikiTalk': ROOT / 'datasets/converted/wiki-talk-temporal.dat',
    'Email': ROOT / 'datasets/converted/email-Eu-core-temporal-Dept1.dat',
    'Zipf_0.5': ROOT / 'datasets/converted/zipf_0.5_32m.dat',
    'Zipf_1.75': ROOT / 'datasets/converted/zipf_1.75_32m.dat',
    'Zipf_3.0': ROOT / 'datasets/converted/zipf_3.0_32m.dat',
}
for i in range(11):
    DATASETS[f'CAIDA_{i}'] = ROOT / f'datasets/raw/CAIDA/{i}.dat'


def count_records(path: Path) -> tuple[Counter, int]:
    size = path.stat().st_size
    if size % RECORD_BYTES:
        raise ValueError(f'{path.name}: size={size} is not divisible by 13; check format')
    expected = size // RECORD_BYTES
    counts: Counter[int] = Counter()
    processed = 0
    started = time.perf_counter()

    with path.open('rb') as stream:
        while chunk := stream.read(CHUNK_RECORDS * RECORD_BYTES):
            if len(chunk) % RECORD_BYTES:
                raise ValueError(f'{path.name}: incomplete 13-byte record')
            # Structured dtype has an exact 13-byte stride. Only the first 4 bytes
            # of each record are interpreted as the key, consistent with HH runners.
            raw = np.frombuffer(chunk, dtype=np.dtype([('key', '<u4'), ('padding', 'V9')]))
            values, freqs = np.unique(raw['key'], return_counts=True)
            counts.update({int(key): int(freq) for key, freq in zip(values, freqs)})
            processed += len(raw)
            elapsed = max(time.perf_counter() - started, 1e-6)
            eta = elapsed * (expected - processed) / processed if processed else 0
            print(f'  [{path.name}] {processed:,}/{expected:,} '
                  f'({processed / expected:.1%}) ETA {eta / 60:.1f} min',
                  end='\r', flush=True)
    print()
    return counts, processed


def fitted_zipf_slope(freq_desc: np.ndarray) -> tuple[float | None, float | None, int]:
    """OLS -slope of log(freq) vs log(rank) for top <=1000 with count >=5.
    Descriptive fitted exponent, not a proof of Zipf or Polygraph alpha.
    """
    subset = freq_desc[:min(1000, len(freq_desc))]
    subset = subset[subset >= 5]
    if len(subset) < 20:
        return None, None, len(subset)
    ranks = np.arange(1, len(subset) + 1, dtype=np.float64)
    x = np.log(ranks)
    y = np.log(subset.astype(np.float64))
    slope, intercept = np.polyfit(x, y, 1)
    residual = y - (slope * x + intercept)
    denom = float(np.sum((y - y.mean()) ** 2))
    r2 = 1 - float(np.sum(residual ** 2)) / denom if denom > 0 else None
    return -float(slope), r2, len(subset)


def make_plot(name: str, freq_desc: np.ndarray, total: int, out_path: Path):
    ranks = np.arange(1, len(freq_desc) + 1)
    freq_fraction = freq_desc / total
    fig, ax = plt.subplots(figsize=(9.5, 5.8), constrained_layout=True)
    ax.loglog(ranks, freq_fraction, linewidth=1.4, label='Empirical rank-frequency')
    colors = ['#237A74', '#A16DDB', '#D08039']
    for phi, color in zip(PHIS, colors):
        hh_count = int(np.count_nonzero(freq_fraction >= phi))
        ax.axhline(phi, color=color, linestyle='--', linewidth=1.3,
                   label=f'phi={phi:g} (trueHH={hh_count})')
    ax.set(title=f'{name}: rank-frequency distribution',
           xlabel='Frequency rank (log scale)',
           ylabel='Relative frequency (log scale)')
    ax.grid(which='both', alpha=0.2)
    ax.legend(fontsize=9)
    fig.savefig(out_path, dpi=180)
    plt.close(fig)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []
    for name, path in DATASETS.items():
        if not path.is_file():
            print(f'[SKIP] {name}: not found: {path}')
            continue
        print(f'\n[START] {name}: {path}')
        counts, total = count_records(path)
        if total == 0:
            print(f'[SKIP] {name}: empty file')
            continue
        frequencies = np.fromiter(counts.values(), dtype=np.int64, count=len(counts))
        frequencies.sort()
        frequencies = frequencies[::-1]
        alpha_fit, fit_r2, fit_n = fitted_zipf_slope(frequencies)
        threshold_counts = {f'trueHH_phi_{phi:g}': int(np.count_nonzero(frequencies >= math.ceil(total * phi)))
                            for phi in PHIS}
        row = {
            'dataset': name,
            'file': str(path),
            'total_records': total,
            'distinct_keys': len(counts),
            'alpha_fit_top1000_freq_ge5': alpha_fit,
            'alpha_fit_r2': fit_r2,
            'alpha_fit_rank_count': fit_n,
            'top1_share': float(frequencies[:1].sum()) / total,
            'top10_share': float(frequencies[:10].sum()) / total,
            'top100_share': float(frequencies[:100].sum()) / total,
            **threshold_counts,
        }
        rows.append(row)
        make_plot(name, frequencies, total, OUT / f'{name}_rank_frequency.png')
        print(f'[DONE] {name}: records={total:,}, distinct={len(counts):,}, '
              f'alpha_fit={alpha_fit}, R2={fit_r2}, '
              f'trueHH={[threshold_counts[k] for k in threshold_counts]}', flush=True)
        del counts, frequencies

        # Save intermediate results after each completed dataset; safe to interrupt.
        with (OUT / 'dataset_distribution_summary.csv').open('w', newline='', encoding='utf-8-sig') as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    print(f'\nSummary: {OUT / "dataset_distribution_summary.csv"}')
    print(f'Plots: {OUT / "<dataset>_rank_frequency.png"}')


if __name__ == '__main__':
    main()
