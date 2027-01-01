"""Initial RTL integration smoke tests; not an end-to-end wire-level 1-Wire test."""
import os,cocotb,asm
from test_cpu import run,start_clock
ROOT=os.path.dirname(os.path.dirname(__file__))
FW=os.path.join(ROOT,'firmware','onewire.asm')
@cocotb.test()
async def test_firmware_assembles(dut):
 await start_clock(dut)
 with open(FW) as f: words,_=asm.assemble(f.read(),FW)
 assert 0<len(words)<=256
@cocotb.test()
async def test_direction_control_low_then_release(dut):
 await start_clock(dut)
 from isa import ldi,out,halt,UIO_OUT,UIO_DIR
 program=[ldi(0,0),out(UIO_OUT,0),ldi(0,1),out(UIO_DIR,0),ldi(0,0),out(UIO_DIR,0),halt()]
 s=await run(dut,program,max_cycles=100)
 assert s.halted and s.uio_out==0 and s.uio_oe==0
