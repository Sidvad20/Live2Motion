"""Give pug.heic (a real iPhone photo with a gain map but older metadata) the MakerNote/XMP fields newer iPhones write."""
import sys,struct,pillow_heif
src,dst=sys.argv[1:3]
d=bytearray(open(src,'rb').read())
h=pillow_heif.open_heif(src); print('xmp',(h.info.get('xmp') or b'')[:300]); ex=h.info['exif']; print(len(ex),ex[:12])
def boxes(s,e):
    while s<e:
        n,t=struct.unpack('>I4s',d[s:s+8]); yield t,s,s+8,s+(n or e-s); s+=n or e-s
meta=next(b for b in boxes(0,len(d)) if b[0]==b'meta'); sub={b[0]:b for b in boxes(meta[2]+4,meta[3])}
# find exif item id
p=sub[b'iinf'][2]; ids={}
for t,s,b,e in boxes(p+(6 if d[p]==0 else 8),sub[b'iinf'][3]):
    v=d[b]; iid=struct.unpack('>H',d[b+4:b+6])[0]; ids.setdefault(bytes(d[b+8:b+12]),[]).append(iid)
print({k:len(v) for k,v in ids.items()})
p=sub[b'iloc'][2]; v=d[p]; a,bb=d[p+4],d[p+5]; os_,ls,bs,ix=a>>4,a&15,bb>>4,bb&15; print('iloc',v,os_,ls,bs,ix)
n=struct.unpack('>H',d[p+6:p+8])[0]; q=p+8; loc=None
for _ in range(n):
    iid=struct.unpack('>H',d[q:q+2])[0]; q+=2
    cm=0
    if v: cm=struct.unpack('>H',d[q:q+2])[0]&15; q+=2
    q+=2; q+=bs; c=struct.unpack('>H',d[q:q+2])[0]; q+=2
    for k in range(c):
        q+=ix if v else 0
        if iid in ids[b'Exif'] and cm==0: loc=(q,c); 
        q+=os_+ls
pos,c=loc; assert c==1 and os_==4 and ls==4 and bs==0
off,ln=struct.unpack('>II',d[pos:pos+8]); item=bytes(d[off:off+ln]); print('exif item',item[:20])
t0=4+struct.unpack('>I',item[:4])[0]; pre,t=item[:t0],bytearray(item[t0:]); E='>' if t[:2]==b'MM' else '<'
def ents(o):
    m=struct.unpack(E+'H',t[o:o+2])[0]; return [(o+2+12*i,)+struct.unpack(E+'HHII',t[o+2+12*i:o+14+12*i]) for i in range(m)]
e0=ents(struct.unpack(E+'I',t[4:8])[0]); exo=next(x[4] for x in e0 if x[1]==0x8769)
mk=next(x for x in ents(exo) if x[1]==0x927c)
note=b'Apple iOS\0\0\x01MM'+struct.pack('>H',2)
do=14+2+24+4
note+=struct.pack('>HHII',0x21,10,1,do)+struct.pack('>HHII',0x30,10,1,do+8)+struct.pack('>I',0)+struct.pack('>iiii',8,10,5,1000)
no=len(t); t+=note; t[mk[0]+4:mk[0]+12]=struct.pack(E+'II',len(note),no)
new=pre+bytes(t); d[pos:pos+8]=struct.pack('>II',len(d)+8,len(new)) 
d+=struct.pack('>I4s',len(new)+8,b'free')+new
o=b'xmlns:photoshop="http://ns.adobe.com/photoshop/1.0/"'; k=d.find(o); assert k>0
d[k:k+len(o)]=b'HDRGainMapVersion="65536"'.ljust(len(o))
open(dst,'wb').write(d)
