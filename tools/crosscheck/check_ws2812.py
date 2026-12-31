from common import *
cpu,why=run(REPO+"/examples/ws2812_strip.asm")
po=port_array(cpu,"POUT"); w=[(v&1) for v in po[1:]]
NS=1000/60
lines,err=sigrok(w,"rgb_led_ws281x:din=0","rgb_led_ws281x")
print("sigrok WS281x decode:",[l.split(": ",1)[1] for l in lines], err[:80] or "")
# own measurement of every pulse
E=[(i,w[i]) for i in range(1,len(w)) if w[i]!=w[i-1]]
rises=[e for e,l in E if l==1]; falls=[e for e,l in E if l==0]
hi=[f-r for r,f in zip(rises,falls)]
lo=[(rises[i+1]-falls[i]) for i in range(len(falls)-1)]
per=[rises[i+1]-rises[i] for i in range(len(rises)-1)]
bits=[1 if h>34 else 0 for h in hi]
print(f"\n{len(bits)} bits = {len(bits)//24} LEDs x 24")
byt=[int("".join(map(str,bits[i:i+8])),2) for i in range(0,len(bits),8)]
print("bytes (G,R,B per LED):",[hex(b) for b in byt])
t0h=sorted(set(h for h,b in zip(hi,bits) if b==0)); t1h=sorted(set(h for h,b in zip(hi,bits) if b==1))
print(f"T0H {t0h} cycles = {[round(x*NS) for x in t0h]} ns | T1H {t1h} cycles = {[round(x*NS) for x in t1h]} ns | bit period {sorted(set(per))} cycles = {[round(x*NS) for x in sorted(set(per))]} ns")
lo0=sorted(set(l for l,b in zip(lo,bits) if b==0)); lo1=sorted(set(l for l,b in zip(lo,bits[:len(lo)]) if b==1))
print(f"T0L {lo0} = {[round(x*NS) for x in lo0]} ns | T1L {lo1} = {[round(x*NS) for x in lo1]} ns")
reset=len(w)-1-falls[-1]
print(f"final low (reset/latch): {reset} cycles = {reset*NS/1000:.0f} us")
def chk(name,v,lo_,hi_): return f"{name}: {'PASS' if lo_<=v<=hi_ else 'FAIL'} ({v:.0f} ns vs {lo_}-{hi_})"
print("\nCLASSIC datasheet (T0H 400+-150, T1H 800+-150, T0L 850+-150, T1L 450+-150, period 1250+-600, reset>50us):")
for nm,vals,l,h in [("T0H",[x*NS for x in t0h],250,550),("T1H",[x*NS for x in t1h],650,950),("T0L",[x*NS for x in lo0],700,1000),("T1L",[x*NS for x in lo1],300,600)]:
    print("   ",*[chk(nm,v,l,h) for v in vals])
print("    reset:", "PASS" if reset*NS/1000>50 else "FAIL")
print("NEWER datasheet (V4: T0H 220-380, T1H 580-1000, T0L 580-1000, T1L see below, reset>280us):")
for nm,vals,l,h in [("T0H",[x*NS for x in t0h],220,380),("T1H",[x*NS for x in t1h],580,1000),("T0L",[x*NS for x in lo0],580,1000)]:
    print("   ",*[chk(nm,v,l,h) for v in vals])
print("    reset:", "PASS" if reset*NS/1000>280 else "FAIL")
print(f"    T1L = {[round(x*NS) for x in lo1]} ns; sources found disagree: 580-1000 ns (DigiKey-hosted V4 sheet) vs 220-420 ns (WS2812B-Mini sheet); neither includes 450-517 ns")

txt = " ".join(l.split(": ",1)[1] for l in lines)
assert all(c in txt for c in ("#ff0000","#00ff00","#0000ff","RESET")), "sigrok WS281x decode"
for v in t0h: assert 250 <= v*NS <= 550 and 220 <= v*NS <= 380
for v in t1h: assert 650 <= v*NS <= 950 and 580 <= v*NS <= 1000
for v in lo0: assert 700 <= v*NS <= 1000
assert reset*NS/1000 > 280
print("\nPASS (T1L against the newer datasheets is reported above, not asserted)")
