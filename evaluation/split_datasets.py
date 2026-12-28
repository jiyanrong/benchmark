
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

DATASETS = [
    "MAWI.dat",
    "syn.dat",
    "wiki-talk-temporal.dat",
]

SOURCE = ROOT / "datasets/converted"
OUTPUT = ROOT / "datasets/splits"

TRAIN_RATIO = 0.7
RECORD_SIZE = 13

OUTPUT.mkdir(parents=True, exist_ok=True)

for filename in DATASETS:
    path = SOURCE / filename

    if not path.exists():
        print("Missing:", path)
        continue

    size = path.stat().st_size

    if size % RECORD_SIZE != 0:
        print("Invalid record size:", filename)
        continue

    total = size // RECORD_SIZE
    train_count = int(total * TRAIN_RATIO)

    train_path = OUTPUT / f"{path.stem}_train.dat"
    test_path = OUTPUT / f"{path.stem}_test.dat"

    with path.open("rb") as fin:
        for target, count in [
            (train_path, train_count),
            (test_path, total - train_count)
        ]:
            with target.open("wb") as fout:
                remaining = count * RECORD_SIZE

                while remaining > 0:
                    chunk = fin.read(min(remaining, 1024 * 1024))

                    if not chunk:
                        raise IOError("Unexpected end of file")

                    fout.write(chunk)
                    remaining -= len(chunk)

    print("\nDataset:", filename)
    print("Total records:", total)
    print("Train records:", train_count)
    print("Test records:", total - train_count)
    print("Train output:", train_path)
    print("Test output:", test_path)

print("\nSplit completed.")
