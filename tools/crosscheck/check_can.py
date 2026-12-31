from common import *
import random
sys.path.insert(0, REPO+"/tools")
import cangen
from crccheck.crc import Crc15Can
print("my bitwise CRC reproduces catalogue:", end=" "); _c=0
for _b in b"123456789":
    for _i in range(7,-1,-1):
        _n=((_b>>_i)&1)^((_c>>14)&1); _c=(_c<<1)&0x7FFF
        if _n: _c^=0x4599
print(hex(_c))
print("independent CRC-15/CAN check value ('123456789'):", hex(Crc15Can.calc(b'123456789')), "(catalogue: 0x59e)")
def sig_decode(wave, bitrate=500000, sp=70):
    lines,err=sigrok(wave,f"can:can_rx=0:nominal_bitrate={bitrate}:sample_point={sp}")
    return [l.split(": ",1)[1] for l in lines], err
# ---------- the example frames
cpu,why=run(REPO+"/examples/can_frame.asm")
w=[(v&1) for v in port_array(cpu,"POUT")[2:]]
ann,err=sig_decode(w)
print("\nexamples/can_frame.asm decoded by sigrok CAN decoder (bitrate 500k, sample point 70%):")
keep=[a for a in ann if not a.startswith("Bit") and not a.startswith("Stuff") and not a.startswith("Reserved") and a not in("Start of frame","End of frame")]
print("   ", " | ".join(keep)); print("    stderr:", err or "none"); print("    warnings:", [a for a in ann if "arn" in a or "rror" in a] or "none")
# ---------- bit-exact comparison with a FRESH encoder written from the spec (not repo code)
def my_frame(ident, data, ext=False, rtr=False):
    b=[]
    def put(v,n): b.extend((v>>(n-1-i))&1 for i in range(n))
    b.append(0)                                      # SOF
    if not ext:
        put(ident,11); b.append(1 if rtr else 0); b.append(0); b.append(0)      # RTR IDE r0
    else:
        put(ident>>18,11); b.append(1); b.append(1); put(ident&0x3FFFF,18); b.append(1 if rtr else 0); b.append(0); b.append(0)  # SRR IDE IDB RTR r1 r0
    put(len(data),4)
    if not rtr:
        for x in data: put(x,8)
    # CRC-15 poly 0x4599 over unstuffed bits, bitwise per ISO 11898-1
    crc=0
    for bit in b:
        nxt=bit ^ ((crc>>14)&1); crc=(crc<<1)&0x7FFF
        if nxt: crc^=0x4599
    put(crc,15)
    # stuffing over SOF..CRC
    out=[];run=0;last=None
    for bit in b:
        out.append(bit)
        run = run+1 if bit==last else 1; last=bit
        if run==5: s=1-bit; out.append(s); last=s; run=1
    out+= [1,1,1]+[1]*7+[1]*3          # CRC del, ACK slot (transmitter recessive), ACK del, EOF7, IFS3
    return out,crc
def sample_wave(w, start, tb):
    return [w[start+int(tb*i+tb/2)] for i in range(0,10000) if start+int(tb*i+tb/2)<len(w)]
ex,_=my_frame(0x123,[0xDE,0xAD,0xBE,0xEF])
sof=next(i for i in range(1,len(w)) if w[i]==0 and w[i-1]==1)
got=[w[sof+120*i+60] for i in range(len(ex))]
print("\nexample frame 1 vs my own encoder: bit-for-bit", "IDENTICAL" if got==ex else "DIFFERENT", f"({len(ex)} bits on the wire)")
# all edges on the 120-cycle grid?
edges=[i for i in range(1,len(w)) if w[i]!=w[i-1]]
frame1=[e for e in edges if e<sof+120*(len(ex)-13)]
print("frame 1: every edge lies on the 120-cycle grid after SOF? offsets (mod 120, cycles):", sorted(set((e-sof)%120 for e in frame1)), "(constant 3 = firmware pin-update point)")
# ---------- random frames incl. extended / remote, several bit rates; sigrok is the judge
random.seed(11)
def make_frames(n):
    fr=[]
    for _ in range(n):
        kind=random.choice(["std","std","ext","rtr","extrtr"])
        ext=kind.startswith("ext"); rtr=kind.endswith("rtr")
        ident=random.randrange(1<<29) if ext else random.randrange(1<<11)
        dl=random.randrange(0,9)
        data=bytes(random.randrange(256) for _ in range(dl)) if not rtr else b""
        fr.append(dict(ident=ident,data=data,extended=ext,rtr=rtr,dlc=dl if rtr else None))
    return fr
def parse(ann):
    import re
    frames=[];cur=None
    num=lambda x:int(re.search(r":\s*(0x[0-9a-fA-F]+|\d+)",x).group(1),0)
    for x in ann:
        if x.startswith("Identifier:"): cur={"id":int(re.search(r":\s*(\d+)",x).group(1)),"data":[]}
        elif x.startswith("Full Identifier:"): cur["full"]=int(re.search(r"\(0x([0-9a-f]+)\)",x).group(1),16)
        elif x.startswith("Data length code:"): cur["dlc"]=num(x)
        elif x.startswith("Data byte"): cur["data"].append(num(x))
        elif x.startswith("ACK delimiter") and cur: frames.append(cur); cur=None
    return frames

def run_frames(fr,tbit):
    src=cangen.program(fr,tbit=tbit,bit=0,gap=100).replace('"../firmware/can_tx.asm"','"'+REPO+'/firmware/can_tx.asm"')
    open("/tmp/canp.asm","w").write(src); cpu=sim.CPU(build("/tmp/canp.asm")); cpu.run(max_cycles=800000)
    return [(v&1) for v in port_array(cpu,"POUT")[2:]]
def bit_exact(w,fr,tbit):
    """compare wire with my spec encoder: sample mid-bit from each SOF"""
    pos=0
    for f in fr:
        sof=next(i for i in range(max(pos,1),len(w)) if w[i]==0 and w[i-1]==1)
        exp,_=my_frame(f["ident"],list(f["data"]) if not f["rtr"] else [0]*f["dlc"],f["extended"],f["rtr"]) if not f["rtr"] else my_frame_rtr(f)
        got=[w[sof+tbit*i+tbit//2] for i in range(len(exp)-0)]
        if got[:len(exp)-13]!=exp[:len(exp)-13] or not all(got[len(exp)-13:]): return False
        # all edges on the grid
        pos=sof+tbit*(len(exp)-13)
    return True
def my_frame_rtr(f):
    # RTR: DLC field carries the requested length, no data field
    ident=f["ident"]; ext=f["extended"]; dlc=f["dlc"]; b=[]
    def put(v,n): b.extend((v>>(n-1-i))&1 for i in range(n))
    b.append(0)
    if not ext: put(ident,11); b+=[1,0,0]
    else: put(ident>>18,11); b+=[1,1]; put(ident&0x3FFFF,18); b+=[1,0,0]
    put(dlc,4)
    crc=0
    for bit in b:
        n=bit^((crc>>14)&1); crc=(crc<<1)&0x7FFF
        if n: crc^=0x4599
    put(crc,15)
    out=[];run=0;last=None
    for bit in b:
        out.append(bit); run=run+1 if bit==last else 1; last=bit
        if run==5: x=1-bit; out.append(x); last=x; run=1
    return out+[1]*13, crc
random.seed(11)
def data_frames(n):
    fr=[]
    for _ in range(n):
        ext=random.random()<0.4; dl=random.randrange(0,9)
        fr.append(dict(ident=random.randrange(1<<29) if ext else random.randrange(1<<11),data=bytes(random.randrange(256) for _ in range(dl)),extended=ext,rtr=False,dlc=None))
    return fr
def rtr_frames(n):
    return [dict(ident=(random.randrange(1<<29) if (e:=random.random()<0.5) else random.randrange(1<<11)),data=b"",extended=e,rtr=True,dlc=random.randrange(0,9)) for _ in range(n)]
tot=bad=0; ex=0
for tbit,rate in [(120,500000),(60,1000000),(240,250000),(36,1666666)]:
    for rep in range(5):
        fr=data_frames(3); w=run_frames(fr,tbit)
        if tbit>=60:
            res=parse(sig_decode(w,rate)[0])
            for f,r in zip(fr,res):
                tot+=1; ok=(r.get("full",r["id"])==f["ident"]) and r["data"]==list(f["data"]); bad+=(not ok)
                if not ok: print("   sigrok MISMATCH",tbit,f,r)
            if len(res)!=len(fr): bad+=1; print("   count",len(res),len(fr))
        ex+=1
        if not bit_exact(w,fr,tbit): bad+=1; print("   bit-exact mismatch data frames",tbit)
    for rep in range(5):
        fr=rtr_frames(3); w=run_frames(fr,tbit); ex+=1
        if not bit_exact(w,fr,tbit): bad+=1; print("   bit-exact mismatch RTR frames",tbit)
print(f"\nrandom std/ext DATA frames judged by sigrok (250k, 500k, 1M): {tot} frames; plus {ex} programs ({ex*3} frames incl. remote frames, 250k..1.67M) compared bit for bit with my own encoder; problems: {bad}")

assert bad == 0, "CAN problems"
# frames whose last five CRC bits are equal need a stuff bit after the CRC: judge them with sigrok too
def trailing(ident):
    b=[0]
    def put(v,n): b.extend((v>>(n-1-i))&1 for i in range(n))
    put(ident,11); b+=[0,0,0]; put(0,4)
    crc=0
    for bit in b:
        n=bit^((crc>>14)&1); crc=(crc<<1)&0x7FFF
        if n: crc^=0x4599
    put(crc,15); run=0; last=None; hit=False
    for i,bit in enumerate(b):
        run=run+1 if bit==last else 1; last=bit
        if run==5:
            hit = hit or i==len(b)-1
            last=1-bit; run=1
    return hit
cands=[i for i in range(2048) if trailing(i)]
fr=[dict(ident=i,data=b"",extended=False,rtr=False,dlc=None) for i in cands[:6]]
w=run_frames(fr,120)
res=parse(sig_decode(w,500000)[0])
print(f"stuff bit after the last CRC bit: {len(cands)} identifiers need one; sigrok decoded {[hex(r['id']) for r in res]}")
assert [r["id"] for r in res]==[f["ident"] for f in fr]
assert bit_exact(w,fr,120)
print("\nPASS")
