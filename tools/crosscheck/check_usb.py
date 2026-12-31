from common import *
import bisect
from crccheck.crc import Crc16Usb
J=(0,1); K=(1,0); SE0=(0,0)
def encode_packet(pid_byte, payload, tb):
    """independent LS encoder -> list of (time_offset, (dp,dm)) edges; returns edges and end time (offset)"""
    bits=[]
    def add(byte): bits.extend((byte>>k)&1 for k in range(8))
    add(0x80)                                   # SYNC, LSB first = 0,0,0,0,0,0,0,1  (KJKJKJKK)
    add(pid_byte)
    for b in payload: add(b)
    stuffed=[]; ones=0
    for i,b in enumerate(bits):
        stuffed.append(b)
        ones = ones+1 if b==1 else 0
        if ones==6: stuffed.append(0); ones=0
    # NRZI from idle J
    level=J; edges=[(0.0,level)]
    for i,b in enumerate(stuffed):
        if b==0: level = K if level==J else J
        edges.append((i*tb, level)) if (i==0 or edges[-1][1]!=level) else None
    n=len(stuffed); t=n*tb
    edges.append((t, SE0)); edges.append((t+2*tb, J)); end=t+3*tb
    return edges, end, stuffed
class Bus:
    def __init__(self, script, err=0.0, turn_bits=3):
        self.k=0; self.dir=0; self.out=0; self.cpu=None
        self.script=script; self.err=err; self.turn=turn_bits
        self.npk=0; self.windows=[]   # (t0, t_end, edges[(t,(dp,dm))])
    def wire_with(self,t,dirv,outv):
        if (dirv>>2)&3: return (outv>>2)&1,(outv>>3)&1
        for (t0,te,ed) in self.windows:
            if t0<=t<te:
                i=bisect.bisect_right([e[0] for e in ed],t)-1; return ed[i][1]
        return J
    def at(self,t):
        log=self.cpu.pin_log
        while self.k<len(log) and log[self.k][0]<=t:
            c,nm,v=log[self.k]; self.k+=1
            if nm=='UIO_DIR':
                was=(self.dir>>2)&3; self.dir=v
                if was and not (v>>2)&3:
                    self.npk+=1
                    resp=self.script.get(self.npk)
                    if resp:
                        pid,payload=resp; tb=40*(1+self.err)
                        ed,end,_=encode_packet(pid,payload,tb)
                        t0=c+self.turn*40
                        self.windows.append((t0,t0+round(end),[(t0+round(o),lv) for o,lv in ed]))
            elif nm=='UIO_OUT': self.out=v
        dp,dm=self.wire_with(t,self.dir,self.out)
        return (0,(dp<<2)|(dm<<3))
desc=[0x12,0x01,0x00,0x02,0x00,0x00,0x00,0x08]
crc=Crc16Usb.calc(bytes(desc)); crcb=[crc&0xFF,crc>>8]
SCRIPT={2:(0xD2,[]), 3:(0x4B,desc+crcb)}     # ACK after DATA0; DATA1 + 8 bytes + CRC16 after IN
EXPECT=[0x80,0xD2,0x80,0x4B]+desc+crcb
def go(err=0.0, turn=3):
    b=Bus(SCRIPT,err,turn)
    cpu=sim.CPU(build(REPO+"/examples/usb_get_descriptor.asm"), inputs=lambda c:b.at(c)); b.cpu=cpu
    cpu.run(max_cycles=60000); b.at(cpu.cycle+400)
    got=[v for (c,nm,v) in cpu.pin_log if nm=='POUT']
    return cpu,b,got
def wire_arrays(cpu,b):
    n=cpu.cycle+400; dirv=outv=0; k=0; log=cpu.pin_log; dp=[0]*n; dm=[1]*n
    for t in range(n):
        while k<len(log) and log[k][0]<=t:
            c,nm,v=log[k]; k+=1
            if nm=='UIO_DIR': dirv=v
            elif nm=='UIO_OUT': outv=v
        dp[t],dm[t]=b.wire_with(t,dirv,outv)
    return dp,dm
cpu,b,got=go()
print("host received on POUT:", [hex(x) for x in got])
print("expected             :", [hex(x) for x in EXPECT], "->", "MATCH" if got==EXPECT else "DIFFERENT")
print(f"whole transfer: {cpu.cycle} cycles = {cpu.cycle/60:.0f} us   (repo doc says 12,456 cycles / 208 us)")
dp,dm=wire_arrays(cpu,b)
samples=[dp[t]|(dm[t]<<1) for t in range(len(dp))]
lines,err=sigrok(samples,"usb_signalling:dp=0:dm=1:signalling=low-speed,usb_packet,usb_request","usb_request")
print("\nsigrok usb_request (transaction level) decode of the wire:")
for l in lines: print("   ",l)
l2,_=sigrok(samples,"usb_signalling:dp=0:dm=1:signalling=low-speed,usb_packet","usb_packet")
print("\nsigrok usb_packet decode (packet level, CRC5/CRC16 verified by sigrok):")
for l in l2: print("   ",l)
l3,_=sigrok(samples,"usb_signalling:dp=0:dm=1:signalling=low-speed","usb_signalling=error:warnings")
print("\nsigrok signalling-layer errors:", l3 or "none")
# edge-grid check of what the HOST sent (host-driven windows only)
host_edges=[]; dirv=0;outv=0;k=0
drv=[]; 
for t in range(len(dp)):
    pass
# bit-grid of host packets: use cpu.pin_log UIO_OUT events (host writes) times
outs=[(c,v) for (c,nm,v) in cpu.pin_log if nm=='UIO_OUT']
dirs=[(c,v) for (c,nm,v) in cpu.pin_log if nm=='UIO_DIR']
print("\nhost packets seen on the wire:", len([1 for (c,v),(c0,v0) in zip(dirs[1:],dirs) if v==0 and v0!=0]), "(SETUP, DATA0, IN, ACK expected = 4)")
# device-clock tolerance sweep and turnaround sweep
print("\nreceiver tolerance: device clock error and turnaround time")
for err in (-0.06,-0.045,-0.03,-0.015,0,0.015,0.03,0.045,0.06):
    ok=[]
    for turn in (2,4,7):
        c,bb,g=go(err,turn); ok.append("ok" if g==EXPECT else "BAD")
    print(f"   device clock {err*100:+5.1f}%  turnaround 2/4/7 bit times: {ok}")
    if abs(err)<=0.03: assert all(x=='ok' for x in ok), 'USB RX fails within +-3% device clock'

assert got == EXPECT, "USB host did not receive the descriptor"
txt = " ".join(l2).upper()
for k in ("SETUP","DATA0","IN","ACK"): assert k in txt, "sigrok did not see a "+k+" packet"
assert not l3, "sigrok signalling errors"
print("\nPASS")
