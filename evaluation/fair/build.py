"""Build only the isolated fair benchmark entry point."""
import ast
import hashlib
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
ALG = ROOT / 'algorithms'
CPU = ALG / 'Elasticsketch/ElasticSketchCode/src/CPU'
ST = ALG / 'stable sketch/Stable-Sketch-main/heavy-item-detection'
SS = ALG / 'SpaceSaving/space-saving-master/space-saving-master/src'
HL = ALG / 'HeavyLocker/HeavyLocker-HeavyLockerSketch-74499f2'
WA = ALG / 'WavingSketch/Waving-Sketch-master/include'
COMMON = CPU / 'heap_addon/common'
FLAGS = ['-O2', '-std=c++17', '-fno-strict-aliasing', '-DFAIR_HH_V1']
if sys.platform == 'win32':
    FLAGS.append('-static')


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def source_hashes():
    sources = [HERE/'worker.cpp', HERE/'benchmark.py', HERE/'build.py',
               HERE.parent/'heap_search_2stage.py', HL/'BOBHASH64.h', ST/'hash.c', ST/'hash.h',
               SS/'space-saving.cpp', SS/'hash-map.cpp', CPU/'common/BOBHash32.cpp',
               COMMON/'BOBHash32.cpp']
    for path in [WA, SS, CPU/'elastic', CPU/'common', COMMON]:
        sources.extend(sorted(path.glob('*.h')))
    return {str(p.relative_to(ROOT)):digest(p) for p in sources}


def build(dest):
    if sys.byteorder != 'little':
        raise RuntimeError('Only little-endian targets are supported')
    dest.mkdir(parents=True, exist_ok=True)
    # Extract C++ only. Never import the legacy POSIX scheduler on Windows.
    src = HERE.parent / 'heap_search_2stage.py'
    tree = ast.parse(src.read_text(encoding='utf-8-sig'))
    cpp = next(ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign)
               and getattr(n.targets[0], 'id', '') == 'CPP')
    kernels = cpp[:cpp.index('struct Truth{')]
    (dest / 'heap_kernels.h').write_text(kernels, encoding='utf8')
    jobs = {
        'LOCK_STABLE': ([HL, ST], [ST/'hash.c']),
        'WAVE': ([WA], []),
        'ELASTIC': ([CPU/'elastic'], ['-mavx2', '-mbmi', CPU/'common/BOBHash32.cpp']),
        'SPACE': ([SS], [SS/'hash-map.cpp', SS/'space-saving.cpp']),
        'HEAPS': ([dest, COMMON], [COMMON/'BOBHash32.cpp'])}
    workers = {}
    for name, (includes, sources) in jobs.items():
        exe = dest / (name + '.exe')
        print('Building', name, flush=True)
        cmd = ['g++', *FLAGS, '-D'+name, *['-I'+str(i) for i in includes],
               HERE/'worker.cpp', *sources, '-o', exe]
        subprocess.run(cmd, check=True)
        subprocess.run([exe, '--check'], check=True)
        workers[name] = exe
    return workers


if __name__ == '__main__':
    build(ROOT / 'build_cache/fair_v1')
