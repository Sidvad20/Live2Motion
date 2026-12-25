import cProfile, io, pstats, sys, tempfile, threading, time
from pathlib import Path
R = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(R), str(R / "packaging")]
import demo_photos
import live2motion_faces as F
import live2motion_picks as P
import numpy as np, os
print(np.__version__, os.cpu_count(), flush=True)
t = Path(tempfile.mkdtemp())
files = []
for i in range(12):
    f = t / f"{i}.jpg"; (demo_photos.face() if i == 3 else demo_photos.scene(i, 0, (900, 1200))).save(f); files.append(f)
s = time.perf_counter(); F.networks(); print("load", time.perf_counter() - s, flush=True)
from PIL import Image
im = Image.open(files[0]).convert("RGB")
for name, call in (("beauty", lambda: F.rate_beauty(im)), ("faces", lambda: F.find_faces(im)), ("judge", lambda: P.judge(files[3]))):
    call(); s = time.perf_counter(); [call() for _ in range(3)]; print(name, (time.perf_counter() - s) / 3, flush=True)
for workers in (1, 2, 4):
    P.os.cpu_count = lambda: workers
    done = []; e = threading.Event()
    def report(n, v):
        done.append(v); len(done) == 12 and e.set()
    s = time.perf_counter(); P.judge_all(files, report, lambda: True); e.wait(120); print("threads", workers, time.perf_counter() - s, len(done), flush=True)
kinds = {}
for name, op in list(F.OPERATIONS.items()):
    def timed(*a, _op=op, _name=name, **k):
        s = time.perf_counter(); r = _op(*a, **k); kinds[_name] = kinds.get(_name, 0) + time.perf_counter() - s; return r
    F.OPERATIONS[name] = timed
F.rate_beauty(im); print("beauty", {k: round(v, 3) for k, v in kinds.items()}); kinds.clear()
F.find_faces(im); print("faces", {k: round(v, 3) for k, v in kinds.items()})
p = cProfile.Profile(); p.runcall(P.judge, files[0]); o = io.StringIO(); pstats.Stats(p, stream=o).sort_stats("tottime").print_stats(14); print(o.getvalue())
