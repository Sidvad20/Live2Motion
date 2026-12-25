import sys,os,shutil,time,subprocess,tempfile
var,heic,bridge,n,js=sys.argv[1:6]; n=int(n)
T=lambda n:{'TD':f'-threads {n}','TE':f'-threads {n} -filter_threads {n}'}
CFG={'no video step':{'NOVID':'1'},'as is':{},'1 thread':T(1),'2 threads':T(2),'resize first':{'ORDER':'1'},'1 thread, resize first':{**T(1),'ORDER':'1'}}
for clip in sys.argv[6:]:
    src=os.path.abspath('srct'); shutil.rmtree(src,ignore_errors=True); os.mkdir(src)
    for i in range(n): shutil.copy(heic,f'{src}/I{i}.HEIC'); shutil.copy(clip,f'{src}/I{i}.MOV')
    for name,c in CFG.items():
        for j in js.split(','):
            out=tempfile.mkdtemp(dir=os.getcwd()); t=time.perf_counter()
            r=subprocess.run([sys.executable,var+'/live2motion.py',src,'-o',out,'-j',j,'--preserve-hdr'],capture_output=True,text=True,env=dict(os.environ,LIVE2MOTION_ULTRAHDR_BRIDGE=bridge,**c)); e=time.perf_counter()-t
            rep=open(out+'/conversion_report.csv',encoding='utf-8-sig').read()
            print(f'THR {clip} j={j} {name}: {e/n:.2f} s/photo hdr={rep.count("ULTRA_HDR,")}/{n}',flush=True); shutil.rmtree(out)
