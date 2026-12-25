"""usage: stages.py repo heic mov bridge label"""
import sys,time,os,shutil,functools,tempfile,subprocess
repo,heic,mov,bridge,label=sys.argv[1:6]
sys.path.insert(0,repo); os.environ['LIVE2MOTION_ULTRAHDR_BRIDGE']=bridge
_w=shutil.which; shutil.which=lambda n,*a,**k: None if 'ffmpeg' in str(n) else _w(n,*a,**k)
import live2motion as c, live2motion_hdr as h, live2motion_apple_hdr as a, live2motion_ultrahdr as u, live2motion_motion_photo as m
from pathlib import Path
T={}
def wrap(mod,n):
    if not hasattr(mod,n): return
    f=getattr(mod,n)
    @functools.wraps(f)
    def g(*A,**K):
        t=time.perf_counter()
        try:return f(*A,**K)
        finally:T.setdefault(n,[]).append(time.perf_counter()-t)
    setattr(mod,n,g)
for mod,n in [(c,'to_jpeg_bytes'),(c,'mov_to_mp4'),(c,'find_ffmpeg'),(h,'probe_image'),(a,'reconstruct_apple_hdr_linear_rgba16f'),(u,'encode_ultrahdr_from_reconstruction'),(u,'_validate_reconstruction_assets'),(m,'write_sdr_motion_photo'),(m,'write_ultrahdr_motion_photo')]: wrap(mod,n)
for mode in ('sdr','hdr'):
    N=5
    for i in range(N+1):
        if i==1: first=T.get('TOTAL',[0])[0]; T.clear()
        d=tempfile.mkdtemp(dir=os.getcwd()); t=time.perf_counter()
        r=c.convert(Path(heic),Path(mov),Path(d)/'aMP.jpg',False,preserve_hdr=mode=='hdr',return_details=True)
        T.setdefault('TOTAL',[]).append(time.perf_counter()-t); sz=str(os.path.getsize(r['output']))+' sha '+__import__('hashlib').sha256(open(r['output'],'rb').read()).hexdigest()[:12]; shutil.rmtree(d)
    print('STAGE',label,mode,r['image_mode'],r['hdr_warning'][-150:] if r['image_mode']!='ULTRA_HDR' else '',sz,'first photo',round(first*1000),'ms')
    for k,v in T.items(): print(f'STAGE    {k:40s}{sum(v)/N*1000:8.0f} ms/photo')
    T.clear()
