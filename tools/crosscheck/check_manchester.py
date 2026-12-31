from common import *
def decode(w, half, nbits):
    """fresh Manchester decoder, IEEE 802.3: 1 = low->high, 0 = high->low. Anchored on first rising edge (first bit is a 0 = high first)."""
    t0=next(i for i in range(1,len(w)) if w[i]==1 and w[i-1]==0)
    bits=[];bad=0
    for k in range(nbits):
        a=w[t0+2*k*half+half//2]; b=w[t0+(2*k+1)*half+half//2]
        if (a,b)==(0,1): bits.append(1)
        elif (a,b)==(1,0): bits.append(0)
        else: bits.append(None); bad+=1
    return t0,bits,bad
def tobytes(bits,msb=True):
    out=[]
    for i in range(0,len(bits)-7,8):
        c=bits[i:i+8]; out.append(int("".join(map(str,c if msb else c[::-1])),2))
    return out
cpu,why=run(REPO+"/examples/manchester_hello.asm")
w=[(v&1) for v in port_array(cpu,"POUT")[1:]]
nb=9*8
t0,bits,bad=decode(w,30,nb)
print("coding errors (a half bit pair that is not 01 or 10):",bad)
print("bytes, MSB first :",[hex(x) for x in tobytes(bits,True)], bytes(tobytes(bits,True)[3:]))
assert bad==0 and bytes(tobytes(bits,True)[3:])==b"Hello\n", "Manchester decode"
print("bytes, LSB first :",[hex(x) for x in tobytes(bits,False)])
edges=[i for i in range(1,len(w)) if w[i]!=w[i-1]]
e=[x for x in edges if t0<=x<t0+2*30*nb]
print("every edge a whole number of half bits (30 cycles) from the first?", sorted(set((x-t0)%30 for x in e)), "-> bit rate", FS/60/1e6,"Mbit/s")
print("bit sequence of the first 3 bytes as sent :","".join(map(str,bits[:24])))
print("Ethernet preamble+SFD on the wire is        : 10101010 10101010 10101011  (octets 55 55 D5 sent LSB first)")
print("-> this transmitter sends octets MSB first, so Ethernet needs each octet bit-reversed (0xAA..0xAB) before the call.")
# speed sweep
print("\nhalf-bit sweep with a single 0xA5 byte (Manchester half bit from 8 to 256 cycles):")
res=[]
for half in (8,9,10,16,30,60,128,255,256):
    src=f".equ MAN_BIT, 0\n.equ MAN_HALF, {half}\n wait 50\n ldi r0, 0x55\n call manchester_tx\n ldi r0, 0xA5\n call manchester_tx\n ldi r0, 0x3C\n call manchester_tx\n wait 5\n clrb POUT, MAN_BIT\n halt\n .include \"{REPO}/firmware/manchester_tx.asm\"\n"
    open("/tmp/m.asm","w").write(src); c=sim.CPU(build("/tmp/m.asm")); c.run(max_cycles=400000)
    ww=[(v&1) for v in port_array(c,"POUT")[1:]]
    t,b,bd=decode(ww,half,24); ok=(tobytes(b)==[0x55,0xA5,0x3C] and bd==0)
    ed=[i for i in range(1,len(ww)) if ww[i]!=ww[i-1] and i>=t]
    grid=sorted(set((x-t)%half for x in ed))
    res.append((half,ok,grid))
    print(f"  half {half:3d} cycles = {FS/(2*half)/1e6:6.3f} Mbit/s : {'ok' if ok else 'BAD'}  edge offsets mod half: {grid}")
# 10 Mbit/s probe
cpu,why=run(REPO+"/examples/manchester_fast_probe.asm")
pw=port_array(cpu,"POUT")
ww=[(v>>7)&1 for v in pw[1:]]
t,b,bd=decode(ww,3,8)
print("\n10 Mbit/s probe (uo[7], half bit 3 cycles): decoded", [hex(x) for x in tobytes(b)], "coding errors",bd)
src=open(REPO+"/examples/manchester_fast_probe.asm").read()

assert all(r[1] and r[2]==[0] for r in res), "Manchester sweep"
assert tobytes(b)==[0x55] and bd==0, "10 Mbit/s probe"
print("\nPASS")
