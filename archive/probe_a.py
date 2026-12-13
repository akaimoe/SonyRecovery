import os
SRC=r'\.\G:'
ALIGN=512
CL=131072
S=17181442048
A=S-14*1024*1024
N=20*1024*1024
def read_at(fd,off,n):
    st=off-(off%ALIGN); sh=off-st
    want=((n+sh+ALIGN-1)//ALIGN)*ALIGN
    os.lseek(fd,st,os.SEEK_SET); out=[]; rem=want
    while rem>0:
        b=os.read(fd,rem)
        if not b: break
        out.append(b); rem-=len(b)
    return b''.join(out)[sh:sh+n]
fd=os.open(SRC,os.O_RDONLY|getattr(os,'O_BINARY',0))
d=read_at(fd,A,N)
il=[];i=0
while True:
    j=d.find(b'ILCE-7CM2',i)
    if j<0: break
    il.append(A+j); i=j+1
au=[];i=0
while True:
    j=d.find(b'\x00\x00\x00\x02\x09',i)
    if j<0: break
    if d[j+5] in (0x10,0x30,0x50,0x70,0x90,0xb0,0xd0,0xf0): au.append(A+j)
    i=j+1
print('window',A,A+N,'S',S,'rel_S',-14*1024*1024)
print('ILCE count',len(il))
print('first ILCE rel', [x-S for x in il[:8]])
print('last  ILCE rel', [x-S for x in il[-8:]])
print('AUD rel first', [x-S for x in au[:6]], 'count',len(au))
# groups by 19456
g=[];cur=[]
for p in il:
    if cur and p-cur[-1]==19456: cur.append(p)
    else:
        if cur: g.append(cur)
        cur=[p]
if cur: g.append(cur)
print('groups',[(len(x),x[0]-S) for x in g])
# zero ratio in the 2MB before S
z=d[12*1024*1024:14*1024*1024]
print('zero_ratio_2MB_before_S', z.count(0)/len(z))
