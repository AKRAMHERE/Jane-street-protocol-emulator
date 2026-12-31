from common import *
from crccheck.crc import Crc16Usb, Crc5Usb, Crc8, Crc8Maxim, Crc15Can
import random
random.seed(5)
# call the firmware routines in the simulator on random data, compare with crccheck
def prog(body, inc, equs):
    return equs+body+f'\n halt\n .include "{REPO}/firmware/{inc}"\n'
def run_src(src, regs=None):
    open("/tmp/c.asm","w").write(src); c=sim.CPU(build("/tmp/c.asm")); c.run(max_cycles=50000); return c
# CRC-16/USB: reflected poly A001, init FFFF, xorout FFFF; r1=low r2=high
bad=0; N=60
for _ in range(N):
    data=[random.randrange(256) for _ in range(random.randrange(0,9))]
    body="  ldi r1, 0xFF\n  ldi r2, 0xFF\n"+"".join(f"  ldi r0, {b}\n  call crc16r_byte\n" for b in data)
    c=run_src(prog(body,"crc16r.asm",".equ CRC16R_POLY_HI, 0xA0\n.equ CRC16R_POLY_LO, 0x01\n"))
    reg=c.regs[1]|(c.regs[2]<<8); fin=reg^0xFFFF
    if fin!=Crc16Usb.calc(bytes(data)): bad+=1
print(f"CRC-16/USB  (crc16r_byte, USB data packets): {N} random messages vs crccheck, mismatches: {bad}")
assert bad == 0
# other reflected 16-bit: Modbus (A001, init FFFF no xorout) via same routine
bad=0
from crccheck.crc import Crc16Modbus
for _ in range(N):
    data=[random.randrange(256) for _ in range(random.randrange(1,9))]
    body="  ldi r1, 0xFF\n  ldi r2, 0xFF\n"+"".join(f"  ldi r0, {b}\n  call crc16r_byte\n" for b in data)
    c=run_src(prog(body,"crc16r.asm",".equ CRC16R_POLY_HI, 0xA0\n.equ CRC16R_POLY_LO, 0x01\n"))
    if (c.regs[1]|(c.regs[2]<<8))!=Crc16Modbus.calc(bytes(data)): bad+=1
print(f"CRC-16/Modbus via the same routine:           {N} messages, mismatches: {bad}")
assert bad == 0
# CRC-5/USB: reflected poly 0x14, init 0x1F, xorout 0x1F, 11 bits (addr 7 + endp 4) sent LSB first -> two calls: 8 bits then 3 bits
bad=0; ex=[]
for addr in range(128):
    for endp in (0,1,2,15):
        v=addr|(endp<<7)
        lo=v&0xFF; hi=(v>>8)&7
        body=f"  ldi r1, 0x1F\n  ldi r0, {lo}\n  ldi r2, 8\n  call crc8r_bits\n  ldi r0, {hi}\n  ldi r2, 3\n  call crc8r_bits\n"
        c=run_src(prog(body,"crc8r.asm",".equ CRC8R_POLY, 0x14\n"))
        fin=c.regs[1]^0x1F
        # independent reference: bitwise CRC-5/USB over 11 bits, poly 0x05 MSB-first reg, bits sent LSB first, as in USB spec 8.3.5
        reg=0x1F
        for i in range(11):
            bit=(v>>i)&1; fb=bit^((reg>>4)&1); reg=(reg<<1)&0x1F
            if fb: reg^=0x05
        ref=(~reg)&0x1F
        # on the wire the CRC is sent MSB first = bit reversal of the register
        ref_wire=int(f"{ref:05b}"[::-1],2)
        if fin!=ref_wire: bad+=1; ex.append((addr,endp,fin,ref_wire))
print(f"CRC-5/USB token CRC, all 128 addresses x endpoints 0,1,2,15 (512 tokens) vs independent bitwise spec algorithm: mismatches {bad}", ex[:2])
assert bad == 0
print("   catalogue check via crccheck:", hex(Crc5Usb.calc(b'123456789')), "(catalogue 0x19) ; known SETUP addr0 endp0 token CRC5 = 0x02 -> firmware says:", end=" ")
body="  ldi r1, 0x1F\n  ldi r0, 0\n  ldi r2, 8\n  call crc8r_bits\n  ldi r0, 0\n  ldi r2, 3\n  call crc8r_bits\n"
c=run_src(prog(body,"crc8r.asm",".equ CRC8R_POLY, 0x14\n")); print(hex(c.regs[1]^0x1F), "(sigrok decoded the same token earlier: CRC5 0x02)")
# CRC-8 poly 0x07 MSB first (SMBus PEC)
bad=0
for _ in range(N):
    data=[random.randrange(256) for _ in range(random.randrange(1,9))]
    body="  ldi r1, 0\n"+"".join(f"  ldi r0, {b}\n  call crc8m_byte\n" for b in data)
    c=run_src(prog(body,"crc8m.asm",".equ CRC8M_POLY, 0x07\n"))
    if c.regs[1]!=Crc8.calc(bytes(data)): bad+=1
print(f"CRC-8 poly 0x07 (SMBus PEC, crc8m_byte):      {N} messages vs crccheck Crc8, mismatches: {bad}")
assert bad == 0
# Maxim/Dallas CRC-8 via crc8r (poly 0x8C, init 0)
bad=0
for _ in range(N):
    data=[random.randrange(256) for _ in range(random.randrange(1,9))]
    body="  ldi r1, 0\n"+"".join(f"  ldi r0, {b}\n  ldi r2, 8\n  call crc8r_bits\n" for b in data)
    c=run_src(prog(body,"crc8r.asm",".equ CRC8R_POLY, 0x8C\n"))
    if c.regs[1]!=Crc8Maxim.calc(bytes(data)): bad+=1
print(f"CRC-8/Maxim (1-Wire) via crc8r_bits:          {N} messages vs crccheck, mismatches: {bad}")
assert bad == 0

print("\nPASS")
