from common import *
ID = [0xEF, 0x40, 0x18]
class Flash:
    def __init__(self, delay): 
        self.cpu=None; self.k=0; self.delay=delay
        self.sck=0; self.cs=1; self.mosi=0; self.miso=0
        self.nbits=0; self.cmd=0; self.fall_after=0; self.pending=[]
        self.rx=[]; self.miso_hist=[(0,0)]; self.sample_log=[]
    def _apply_pending(self, upto):
        while self.pending and self.pending[0][0] <= upto:
            tt,v = self.pending.pop(0); self.miso=v; self.miso_hist.append((tt,v))
    def at(self, t):
        log=self.cpu.pin_log
        while self.k < len(log) and log[self.k][0] <= t:
            c,nm,v = log[self.k]; self.k+=1
            if nm!="POUT": continue
            self._apply_pending(c)
            sck=(v>>1)&1; mosi=(v>>2)&1; cs=(v>>3)&1
            if cs==0 and self.cs==1: self.nbits=0; self.cmd=0; self.fall_after=0
            if cs==1 and self.cs==0: self.miso_hist.append((c,0)); self.miso=0; self.pending=[]
            if cs==0:
                if sck==1 and self.sck==0:                    # rising edge, mode 0: slave samples MOSI
                    self.rx.append(mosi)
                    if self.nbits<8: self.cmd=(self.cmd<<1)|mosi
                    self.nbits+=1
                if sck==0 and self.sck==1 and self.nbits>=8 and self.cmd==0x9F:   # falling edge: shift out next bit
                    i=self.fall_after; self.fall_after+=1
                    if i < 24:
                        bit=(ID[i//8]>>(7-i%8))&1
                        self.pending.append((c+self.delay, bit))
            self.sck,self.mosi,self.cs=sck,mosi,cs
        self._apply_pending(t)
        return (self.miso<<1, 0)

def go(delay):
    f=Flash(delay)
    cpu=sim.CPU(build(REPO+"/examples/spi_read_id.asm"), inputs=lambda c: f.at(c))
    f.cpu=cpu
    cpu.run(max_cycles=20000)
    return cpu,f
cpu,f=go(1)
print("r5,r6,r7 =", [hex(cpu.regs[i]) for i in (5,6,7)], "expect", [hex(x) for x in ID])
print("MOSI bits seen by the flash on rising edges:", "".join(map(str,f.rx[:8])), "(0x9F = 10011111) then", "".join(map(str,f.rx[8:])))
# wire waveform for sigrok
n=cpu.cycle+2; po=port_array(cpu,"POUT",n)
mi=[0]*n; h=f.miso_hist; k=0; cur=0
for t in range(n):
    while k<len(h) and h[k][0]<=t: cur=h[k][1]; k+=1
    mi[t]=cur
samples=[ (po[t]&0x0E) | (mi[t]<<4) for t in range(n)]       # ch1=SCK ch2=MOSI ch3=CS ch4=MISO
lines,err=sigrok(samples,"spi:clk=1:mosi=2:cs=3:miso=4:cpol=0:cpha=0:wordsize=8:bitorder=msb-first","spi=mosi-data:miso-data:warnings")
print("sigrok SPI decode  mode0 msb-first:")
for l in lines: print("   ",l)
l2,_=sigrok(samples,"spi:clk=1:mosi=2:cs=3:miso=4,spiflash:cs_polarity=active-low:chip=winbond_w25q128","spiflash=cmd:warnings:fields:field-bytes")
# SCK timing from edges
sck=[(po[t]>>1)&1 for t in range(n)]
rises=[t for t in range(1,n) if sck[t]==1 and sck[t-1]==0]; falls=[t for t in range(1,n) if sck[t]==0 and sck[t-1]==1]
per=[b-a for a,b in zip(rises,rises[1:])]; hi=[fa-ri for ri,fa in zip(rises,falls)]
print(f"SCK period cycles: {sorted(set(per))} -> {FS/ min(per)/1e6:.3f} MHz (slowest {FS/max(per)/1e6:.3f} MHz); high time {sorted(set(hi))} cycles")
# MOSI setup / hold around each rising edge
mo=[(po[t]>>2)&1 for t in range(n)]
chg=[t for t in range(1,n) if mo[t]!=mo[t-1]]
su=[]; hd=[]
for r in rises:
    prev=[c for c in chg if c<=r]; nxt=[c for c in chg if c>r]
    if prev: su.append(r-prev[-1])
    if nxt: hd.append(nxt[0]-r)
print(f"MOSI setup before rising edge: min {min(su)} cycles = {min(su)*1000/60:.0f} ns; hold after: min {min(hd)} cycles = {min(hd)*1000/60:.0f} ns")
cs=[(po[t]>>3)&1 for t in range(n)]
c_fall=[t for t in range(1,n) if cs[t]==0 and cs[t-1]==1][0]; c_rise=[t for t in range(1,n) if cs[t]==1 and cs[t-1]==0][0]
print(f"CS low->first SCK rise: {rises[0]-c_fall} cycles ({(rises[0]-c_fall)*1000/60:.0f} ns); last SCK fall->CS high: {c_rise-falls[-1]} cycles ({(c_rise-falls[-1])*1000/60:.0f} ns)")
print("\nMISO output delay sweep (flash changes MISO this many cycles after SCK falls):")
good=[]
for d in [0,1,5,10,15,20,24,26,28,30,35]:
    c,_=go(d); ok=[c.regs[i] for i in (5,6,7)]==ID; good.append((d,ok))
    print(f"  {d:2d} cycles ({d*1000/60:5.0f} ns): {'OK' if ok else 'BAD '+str([hex(c.regs[i]) for i in (5,6,7)])}")

assert [cpu.regs[i] for i in (5,6,7)] == ID
txt = " ".join(lines).upper()
assert all(x in txt for x in ("9F","EF","40","18")), "sigrok SPI decode lacks the command or ID bytes"
assert all(ok for d,ok in good if d <= 20), "SPI fails for a MISO delay up to 330 ns"
print("\nPASS")
