"""usage: batch.py label heic mov n workers cmd...   runs the converter as the app does"""
import sys,os,shutil,time,subprocess,tempfile
label,heic,mov,n,js=sys.argv[1:6]; cmd=sys.argv[6:]; n=int(n)
src=os.path.abspath('src'); shutil.rmtree(src,ignore_errors=True); os.mkdir(src)
for i in range(n): shutil.copy(heic,f'{src}/IMG_{i:04d}.HEIC'); shutil.copy(mov,f'{src}/IMG_{i:04d}.MOV')
env=dict(os.environ,PATH=os.pathsep.join(p for p in os.environ['PATH'].split(os.pathsep) if not os.path.exists(os.path.join(p,'ffmpeg.exe'))))
for mode in ('sdr','hdr'):
    for j in js.split(','):
        out=tempfile.mkdtemp(dir=os.getcwd()); t=time.perf_counter()
        r=subprocess.run([*cmd,src,'-o',out,'-j',j]+(['--preserve-hdr'] if mode=='hdr' else []),capture_output=True,text=True,env=env); e=time.perf_counter()-t
        rep=open(out+'/conversion_report.csv',encoding='utf-8-sig').read()
        print(f'BATCH {label} {mode} j={j} n={n}: {e:.1f}s = {e/n*1000:.0f} ms/photo rc={r.returncode} hdr={rep.count("ULTRA_HDR")} {r.stderr[-300:]}',flush=True); shutil.rmtree(out)
