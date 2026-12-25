import sys,time,os,shutil
repo,heic=sys.argv[1:3]; sys.path.insert(0,repo)
import live2motion_apple_hdr as a, cProfile,pstats,numpy as np
a.reconstruct_apple_hdr_linear_rgba16f(heic,'r0')
shutil.rmtree('r1',ignore_errors=True)
p=cProfile.Profile();p.enable();a.reconstruct_apple_hdr_linear_rgba16f(heic,'r1');p.disable()
pstats.Stats(p).sort_stats('tottime').print_stats(9)
for n in range(3):
    b=np.ones(12192768*4,'<f2'); t=time.perf_counter()
    with open('z.bin','wb') as f: f.write(b)
    u=time.perf_counter(); open('z.bin','rb').read(); print('PROF raw write %.0f ms read %.0f ms'%((u-t)*1000,(time.perf_counter()-u)*1000)); os.remove('z.bin')
