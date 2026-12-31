import os
import random
exec(open(os.path.join(os.path.dirname(os.path.abspath(__file__)),'check_usb.py')).read().split("cpu,b,got=go()")[0])
random.seed(7)
HDR="        .equ USB_MASK, 0x0C\n        .equ USB_J, 0x08\n"
def tx_prog(pidbyte, payload):
    L=[HDR,"        call usb_tx_start"]
    for b in [pidbyte]+payload: L+= [f"        ldi r0, {b}","        call usb_tx_byte"]
    L+=["        call usb_tx_end","        halt",'        .include "'+REPO+'/firmware/usb_tx.asm"']
    return "\n".join(L)+"\n"
def run_tx(pidbyte,payload):
    p="/tmp/usbtx.asm"; open(p,"w").write(tx_prog(pidbyte,payload))
    b=Bus({},0,3); cpu=sim.CPU(build(p),inputs=lambda c:b.at(c)); b.cpu=cpu; cpu.run(max_cycles=20000)
    dp,dm=wire_arrays(cpu,b)
    return cpu,[dp[t]|(dm[t]<<1) for t in range(len(dp))],dp,dm
cases={"all 0xFF":[0xFF]*8,"all 0x00":[0]*8,"0x80 pattern":[0x80]*8,"0x7F pattern":[0x7F]*8,"random A":[random.randrange(256) for _ in range(8)],"random B":[random.randrange(256) for _ in range(8)],"empty (ZLP)":[]}
print("HOST TX, DATA1 packets, wire decoded by sigrok usb_packet:")
for name,pl in cases.items():
    c=Crc16Usb.calc(bytes(pl)); full=pl+[c&0xFF,c>>8]
    cpu,smp,dp,dm=run_tx(0x4B,full)
    lines,_=sigrok(smp,"usb_signalling:dp=0:dm=1:signalling=low-speed,usb_packet","usb_packet")
    data=[int(l.split("Databyte: ")[1],16) for l in lines if "Databyte" in l]
    crcl=[l.split(": ",1)[1] for l in lines if "CRC16" in l]
    pid=[l.split(": ",1)[1] for l in lines if "PID" in l]
    # my own stuff-bit count and edge-grid check
    edges=[t for t in range(1,len(dp)) if (dp[t],dm[t])!=(dp[t-1],dm[t-1])]
    sop=edges[0]; off=[(e-sop)%40 for e in edges[:-2]]   # exclude EOP transitions
    assert data==pl, 'USB TX payload decoded wrong'
    print(f"  {name:13s} pid={pid} data={'ok' if data==pl else 'WRONG '+str(data)} sigrok-CRC={crcl} expected={hex(Crc16Usb.calc(bytes(pl)))} edge-grid offsets(cycles)={sorted(set(off))} cycles={cpu.cycle}")
print("\nHOST RX, device sends worst-case stuffing, bytes captured on POUT by usb_rx:")
def rx_prog():
    return HDR+"        call usb_rx\n        halt\n"+'        .include "'+REPO+'/firmware/usb_rx.asm"\n'
def run_rx(payload, err, pid=0x4B):
    c=Crc16Usb.calc(bytes(payload)); full=payload+[c&0xFF,c>>8]
    tb=40*(1+err); ed,end,_=encode_packet(pid,full,tb); t0=300
    b=Bus({},0,3); b.windows=[(t0,t0+round(end),[(t0+round(o),lv) for o,lv in ed])]
    open("/tmp/usbrx.asm","w").write(rx_prog())
    cpu=sim.CPU(build("/tmp/usbrx.asm"),inputs=lambda cy:b.at(cy)); b.cpu=cpu; cpu.run(max_cycles=20000)
    return [v for (cc,nm,v) in cpu.pin_log if nm=='POUT'], [0x80,pid]+full
bad=0; tot=0
for name,pl in cases.items():
    row=[]
    for err in (-0.015,0,0.015):
        got,exp=run_rx(pl,err); tot+=1; ok=(got==exp); bad+= (not ok); row.append("ok" if ok else "BAD")
    print(f"  {name:13s} device clock -1.5/0/+1.5%: {row}")
for i in range(40):
    pl=[random.randrange(256) for _ in range(random.randrange(0,9))]
    for err in (-0.015,0,0.015):
        got,exp=run_rx(pl,err); tot+=1; bad+=(got!=exp)
print(f"  + 40 random payloads x 3 clock errors: total {tot} receptions, {bad} wrong")

assert bad == 0, "USB RX mismatches"
print("\nPASS")
