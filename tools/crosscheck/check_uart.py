from common import *
T = FS/115200
# ---------- TX ----------
cpu, why = run(REPO + "/examples/uart_hello.asm")
w = [(v & 1) for v in port_array(cpu, "POUT")[2:]]
lines, err = sigrok(w, "uart:rx=0:baudrate=115200:format=hex", "uart=rx-data:rx-warnings")
print("TX decoded by sigrok:", [l.split(": ",1)[1] for l in lines], "| stderr:", err[:80] or "none")
# per-frame edge accuracy against the ideal 115200 grid, re-anchored on each start bit
edges = [i for i in range(1, len(w)) if w[i] != w[i-1]]
fall = [e for e in edges if w[e] == 0]
starts = [fall[0]]
for e in fall:
    if e >= starts[-1] + 9.5*T: starts.append(e)
worst = 0
for s0 in starts:
    for e in edges:
        if s0 < e < s0 + 9.6*T:
            k = round((e-s0)/T); worst = max(worst, abs(e-(s0+k*T)))
print(f"TX: {len(starts)} frames, worst edge inside a frame {worst:.2f} cycles = {worst/T*100:.2f}% of a bit; start-to-start {sorted(set(b-a for a,b in zip(starts,starts[1:])))} cycles (ideal {10*T:.1f})")
assert bytes(int(l.split(": ",1)[1].replace("0x",""),16) for l in lines) == b"Hello\n", "UART TX did not decode to Hello"
assert worst/T < 0.02, "UART TX edges off the 115200 grid"

# ---------- RX / echo ----------
def uart_wave(data, scale=1.0, gap_bits=14, lead=2000, stop_bits=1):
    """independent encoder: 8N1 LSB first, baud scaled by `scale` (1.02 = sender 2% slow... see below)"""
    tb = T*scale; lv=[]; t=0.0; edges=[(0,1)]
    t = lead
    for b in data:
        bits=[0]+[(b>>k)&1 for k in range(8)]+[1]*stop_bits
        for j,x in enumerate(bits): edges.append((t+j*tb, x))
        t += len(bits)*tb + gap_bits*T
    end = int(t+3000)
    arr=[1]*end; cur=1; k=1
    for n in range(end):
        while k<len(edges) and edges[k][0]<=n: cur=edges[k][1]; k+=1
        arr[n]=cur
    return arr
def echo(data, scale):
    wv = uart_wave(data, scale)
    cpu = sim.CPU(build(REPO+"/examples/uart_echo.asm"), inputs=lambda c: (wv[c] if c < len(wv) else 1, 0))
    cpu.run(max_cycles=len(wv))
    w = [(v & 1) for v in port_array(cpu, "POUT", len(wv))[2:]]
    lines, _ = sigrok(w, "uart:rx=0:baudrate=115200:format=hex", "uart=rx-data")
    return [int(l.split(": ",1)[1],16) for l in lines]
data = [0x55, 0xA3, 0x00, 0xFF, 0x7E, 0x80, 0x01, 0xC9]
print("\nRX (echo) with sender baud error: sender slower(+)/faster(-)")
ok_range = []
for pct in [-6,-5,-4,-3,-2,-1,0,1,2,3,4,5,6]:
    got = echo(data, 1+pct/100)
    flag = "OK " if got==data else "BAD"
    print(f"  {pct:+d}%  {flag} {[hex(x) for x in got] if got!=data else ''}")
    if got==data: ok_range.append(pct)
print("RX tolerance window found:", min(ok_range), "to", max(ok_range), "percent")

assert min(ok_range) <= -4 and max(ok_range) >= 4, "UART RX tolerance narrower than +-4% (design value is +-5%)"
print("\nPASS")
