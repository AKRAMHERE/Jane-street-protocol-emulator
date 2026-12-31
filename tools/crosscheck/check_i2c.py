from common import *
import heapq
NS=1000/60
class Bus:
    """open-drain I2C wire + 24C02-style slave at 0x50. Event driven from the CPU pin_log."""
    def __init__(self, addr=0x50, delay=4, stretch=0):
        self.addr=addr; self.delay=delay; self.stretch=stretch
        self.cpu=None; self.k=0
        self.dir=0; self.out=0
        self.s_sda_low=False; self.s_scl_low_until=-1
        self.sda=1; self.scl=1
        self.q=[]; self.seq=0
        self.trace=[(0,1,1)]; self.violations=[]
        self.mem=[0xFF]*256; self.ptr=0
        self.mode='idle'; self.bits=0; self.shift=0; self.rw=0; self.first=True; self.txbyte=0; self.acked=True
        self.log=[]
    def sched(self,t,fn): self.seq+=1; heapq.heappush(self.q,(t,self.seq,fn))
    def master_low(self,bit): return bool((self.dir>>bit)&1) and not ((self.out>>bit)&1)
    def master_high_drive(self,bit): return bool((self.dir>>bit)&1) and bool((self.out>>bit)&1)
    def wires(self,t):
        sda = 0 if (self.master_low(0) or self.s_sda_low) else 1
        scl_s_low = t < self.s_scl_low_until
        scl = 0 if (self.master_low(1) or scl_s_low) else 1
        return sda,scl
    def update(self,t):
        sda,scl=self.wires(t)
        if (sda,scl)==(self.sda,self.scl): return
        osda,oscl=self.sda,self.scl; self.sda,self.scl=sda,scl
        self.trace.append((t,sda,scl))
        if osda!=sda and oscl==1 and scl==1:                      # SDA moved while SCL high
            if sda==0: self.on_start(t)
            else: self.on_stop(t)
        elif oscl==0 and scl==1: self.on_rise(t)
        elif oscl==1 and scl==0 and osda==sda: self.on_fall(t)
        elif oscl!=scl and osda!=sda: self.violations.append(f"SDA and SCL changed in same cycle at {t}")
    def on_start(self,t): self.mode='addr'; self.bits=0; self.shift=0; self.first=True; self.log.append(('START',t)); self.s_sda_low=False
    def on_stop(self,t): self.mode='idle'; self.log.append(('STOP',t)); self.s_sda_low=False
    def on_rise(self,t):
        if self.mode=='idle': return
        if self.mode in ('addr','wdata','waddr') and self.bits<8:
            self.shift=((self.shift<<1)|self.sda)&0xFF; self.bits+=1
        elif self.mode=='tx' and self.bits<8:
            if self.master_low(0): self.violations.append(f"master pulling SDA while slave sends a 1/0 at {t} bit#{self.bits} byte={hex(self.txbyte)} sda={self.sda}")
            self.bits+=1
        elif self.bits==8:                                         # 9th clock
            self.bits=9
            if self.mode=='tx': self.acked=(self.sda==0)           # master ACK/NACK
    def on_fall(self,t):
        d=self.delay
        if self.mode=='idle': return
        if self.bits==8 and self.mode in ('addr','wdata','waddr'):
            # decide on ACK
            accept=True
            if self.mode=='addr':
                accept=((self.shift>>1)==self.addr); self.rw=self.shift&1
                self.pending='tx' if self.rw else 'waddr'
            elif self.mode=='waddr': self.ptr=self.shift; self.pending='wdata'
            else: self.mem[self.ptr]=self.shift; self.ptr=(self.ptr+1)&0xFF; self.pending='wdata'
            self.log.append((self.mode,hex(self.shift),'ACK' if accept else 'NACK'))
            if accept:
                self.sched(t+d, lambda tt:self.setsda(tt,True))
                self.after_ack=self.pending
            else: self.after_ack='idle'
            if self.stretch: self.s_scl_low_until=t+self.stretch+1
        elif self.bits==9:
            self.s_sda_low=False; self.bits=0
            nm=getattr(self,'after_ack',None) if self.mode!='tx' else ('tx' if self.acked else 'idle')
            if self.mode=='tx': nm='tx' if self.acked else 'idle'
            self.mode=nm; self.shift=0
            if self.mode=='tx': self.load_tx(t)
            self.sched(t+d, lambda tt:self.update(tt))
        elif self.mode=='tx' and self.bits<8: self.drive_bit(t)
        elif self.mode=='tx' and self.bits==8: self.sched(t+d, lambda tt:self.setsda(tt,False))   # release SDA for the master's ACK/NACK
    def load_tx(self,t):
        self.txbyte=self.mem[self.ptr]; self.ptr=(self.ptr+1)&0xFF; self.log.append(('read',hex(self.txbyte))); self.drive_bit(t)
    def drive_bit(self,t):
        b=(self.txbyte>>(7-self.bits))&1
        self.sched(t+self.delay, lambda tt:self.setsda(tt, b==0))
    def setsda(self,t,low): self.s_sda_low=low; self.update(t)
    def at(self,t):
        while True:
            nxt_master = self.cpu.pin_log[self.k][0] if self.k<len(self.cpu.pin_log) else 10**18
            nxt_slave = self.q[0][0] if self.q else 10**18
            nx=min(nxt_master,nxt_slave)
            # SCL stretch release time as an event
            if self.s_scl_low_until>t and False: pass
            if nx>t: break
            if nxt_slave<=nxt_master:
                tt,_,fn=heapq.heappop(self.q); fn(tt)
            else:
                c,nm,v=self.cpu.pin_log[self.k]; self.k+=1
                if nm=='UIO_DIR': self.dir=v
                elif nm=='UIO_OUT': self.out=v
                self.update(c)
        # stretch expiry
        self.update(t)
        sda,scl=self.wires(t)
        return (0,(sda)|(scl<<1))
def go(addr=0x50, delay=4, stretch=0):
    b=Bus(addr=addr,delay=delay,stretch=stretch)
    cpu=sim.CPU(build(REPO+"/examples/i2c_eeprom.asm"), inputs=lambda c:b.at(c)); b.cpu=cpu
    cpu.run(max_cycles=400000); b.at(cpu.cycle+50)
    return cpu,b
cpu,b=go()
print("r4 (0 = every byte ACKed) =",cpu.regs[4], " read back r5,r6,r7 =",[hex(cpu.regs[i]) for i in (5,6,7)], " EEPROM[0:3] =",[hex(x) for x in b.mem[:3]])
print("bus protocol violations:",b.violations or "none"); print("UIO_OUT ever set high on SDA/SCL (not open drain)?", any(nm=='UIO_OUT' and (v&3) for (_,nm,v) in cpu.pin_log))
print("transfer log:", [x for x in b.log if x[0] in ('START','STOP')].__len__(),"START/STOP events;", [x for x in b.log if x[0]!='START' and x[0]!='STOP'])
# ---- wire waveform -> sigrok
n=cpu.cycle+6; sd=[1]*n; sc=[1]*n; k=0; cs,cl=1,1
tr=b.trace
for t in range(n):
    while k<len(tr) and tr[k][0]<=t: cs,cl=tr[k][1],tr[k][2]; k+=1
    sd[t]=cs; sc[t]=cl
samples=[sd[t]|(sc[t]<<1) for t in range(n)]
lines,err=sigrok(samples,"i2c:sda=0:scl=1:address_format=unshifted","i2c=start:repeat-start:address-write:address-read:data-write:data-read:ack:nack:stop:warnings")
print("sigrok I2C decode:"); print("   ", " | ".join(l.split(": ",1)[1] for l in lines)); print("   stderr:",err[:100] or "none")
# ---- timing against NXP UM10204 Fast-mode (400 kHz)
rises=[t for (t,s,c),(t0,s0,c0) in zip(tr[1:],tr) if c==1 and c0==0]; falls=[t for (t,s,c),(t0,s0,c0) in zip(tr[1:],tr) if c==0 and c0==1]
def g(ev):
    return ev
sda_ev=[(t,s) for (t,s,c),(t0,s0,c0) in zip(tr[1:],tr) if s!=s0]
starts=[t for (t,s,c),(t0,s0,c0) in zip(tr[1:],tr) if s==0 and s0==1 and c==1 and c0==1]
stops =[t for (t,s,c),(t0,s0,c0) in zip(tr[1:],tr) if s==1 and s0==0 and c==1 and c0==1]
def nxt(lst,t): 
    for x in lst:
        if x>t: return x
tLOW=[nxt(rises,f)-f for f in falls if nxt(rises,f)]; tHIGH=[nxt(falls,r)-r for r in rises if nxt(falls,r)]
period=[b2-a for a,b2 in zip(rises,rises[1:]) if b2-a<400]
tHDSTA=[nxt(falls,s)-s for s in starts]
tSUSTA=[s-max(r for r in rises if r<s) for s in starts if any(r<s for r in rises)]
tSUSTO=[s-max(r for r in rises if r<s) for s in stops if any(r<s for r in rises)]
tBUF=[nxt(starts,s)-s for s in stops if nxt(starts,s)]
# data setup/hold: SDA changes while SCL low
tSUDAT=[];tHDDAT=[]
for (t,s) in sda_ev:
    c=[cc for (tt,ss,cc) in tr if tt<=t][-1]
    if c==0:
        r=nxt(rises,t); f=max([ff for ff in falls if ff<=t] or [None]) if [ff for ff in falls if ff<=t] else None
        if r: tSUDAT.append(r-t)
        if f is not None: tHDDAT.append(t-f)
ns=lambda x:min(x)*NS
print(f"\nI2C timing vs NXP UM10204 Fast-mode (min / required):")
print(f"  SCL frequency   fastest period {min(period)} cycles = {FS/min(period)/1e3:.0f} kHz           (<= 400 kHz)")
print(f"  tLOW            {ns(tLOW):6.0f} ns  (>= 1300)")
print(f"  tHIGH           {ns(tHIGH):6.0f} ns  (>= 600)")
print(f"  tHD;STA         {ns(tHDSTA):6.0f} ns  (>= 600)")
print(f"  tSU;STA (rep.)  {ns(tSUSTA):6.0f} ns  (>= 600)   [min over START and repeated START]")
print(f"  tSU;STO         {ns(tSUSTO):6.0f} ns  (>= 600)")
print(f"  tBUF            {ns(tBUF):6.0f} ns  (>= 1300)")
print(f"  tSU;DAT         {ns(tSUDAT):6.0f} ns  (>= 100)    [master-driven bits; slave bits are my model's 67 ns delay, not firmware]")
print(f"  tHD;DAT         {ns(tHDDAT):6.0f} ns  (>= 0, after SCL fell)")
print("\nOther scenarios:")
c2,b2=go(addr=0x51); print("  wrong slave address (0x51 on bus): r4 =",c2.regs[4]," (nonzero = NACK seen) ; violations:",b2.violations or "none")
for st in (0,150,600):
    c3,b3=go(stretch=st); assert c3.regs[4]==0 and [c3.regs[i] for i in (5,6,7)]==[0xDE,0xAD,0xBE] and not b3.violations, "I2C fails with clock stretching"
    print(f"  slave stretches SCL {st:3d} cycles ({st*NS/1000:.2f} us) after each ACK: r4={c3.regs[4]} read={[hex(c3.regs[i]) for i in (5,6,7)]} violations={b3.violations or 'none'}")

assert cpu.regs[4]==0 and [cpu.regs[i] for i in (5,6,7)]==[0xDE,0xAD,0xBE] and b.mem[:3]==[0xDE,0xAD,0xBE]
assert not b.violations, b.violations
assert any("NACK" in l.upper() for l in lines), "last read byte was not NACKed"
assert c2.regs[4]!=0, "wrong address was not detected"
assert FS/min(period)<=400e3 and ns(tLOW)>=1300 and ns(tHIGH)>=600 and ns(tHDSTA)>=600 and ns(tSUSTA)>=600 and ns(tSUSTO)>=600 and ns(tBUF)>=1300 and ns(tSUDAT)>=100, "I2C Fast-mode timing violated"
print("\nPASS")
