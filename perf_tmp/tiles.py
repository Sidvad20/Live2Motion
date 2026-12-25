import sys,time,shutil
repo,heic=sys.argv[1:3]; sys.path.insert(0,repo)
import live2motion_apple_hdr as a, cProfile,pstats
for mem in (True,False):
    for t in (128,64,32,16,8,4,128,16,8):
        best=9
        for _ in range(4):
            s=time.perf_counter(); r=a.reconstruct_apple_hdr_linear_rgba16f(heic,'r1',tile_rows=t,keep_in_memory=mem); best=min(best,time.perf_counter()-s); shutil.rmtree('r1')
        print(f'TILE mem={mem} rows={t}: {best*1000:.0f} ms',flush=True)
p=cProfile.Profile();p.enable();a.reconstruct_apple_hdr_linear_rgba16f(heic,'r1',tile_rows=8,keep_in_memory=True);p.disable()
pstats.Stats(p).sort_stats('tottime').print_stats(10)
