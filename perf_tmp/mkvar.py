import sys
p=sys.argv[1]+'/live2motion.py'; s=open(p,encoding='utf-8').read()
o='''ffmpeg, "-y", "-loglevel", "error", "-i", str(mov),
        "-map", "0:v:0", "-map", "0:a:0?", "-map_metadata", "-1",'''
assert o in s
s=s.replace(o,'''ffmpeg, "-y", "-loglevel", "error", *os.environ.get("TD","").split(), "-i", str(mov),
        "-map", "0:v:0", "-map", "0:a:0?", "-map_metadata", "-1", *os.environ.get("TE","").split(),''')
o='''    if transfer in ("arib-std-b67", "smpte2084"):
        steps +='''
assert o in s
s=s.replace(o,'''    if os.environ.get("ORDER"):
        steps += ["fps=30", "zscale=w='2*round(iw*min(1,1080/min(iw,ih))/2)':h='2*round(ih*min(1,1080/min(iw,ih))/2)'"]
'''+o)
o='                mov_to_hdr_photo_mp4(mov, hdr_mp4_path)\n'; assert o in s
s=s.replace(o,'                shutil.copy(mp4_path, hdr_mp4_path) if os.environ.get("NOVID") else mov_to_hdr_photo_mp4(mov, hdr_mp4_path)\n')
open(p,'w',encoding='utf-8').write(s)
