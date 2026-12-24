"""End-to-end tests: assembly text -> assembler -> CPU simulation.

These check that what the assembler produces actually behaves as written.
Run with the other CPU tests:  make -B -f Makefile.cpu
"""

import cocotb

import asm
from test_cpu import run, start_clock


def program(source):
    words, _ = asm.assemble(source, "<test>")
    return words


@cocotb.test()
async def test_asm_counting_loop(dut):
    await start_clock(dut)
    src = """
            ldi  r0, 4
            ldi  r1, 0
            ldi  r2, 1
    loop:   add  r1, r2
            djnz r0, loop
            halt
    """
    s = await run(dut, program(src))
    assert s.r[1] == 4, "loop body should run 4 times"
    assert s.cycles == 12, "3 setup + 4 x (ADD + DJNZ) + HALT"


@cocotb.test()
async def test_asm_call_with_forward_label_and_equ(dut):
    await start_clock(dut)
    src = """
            .equ MASK, 0xF0
            ldi  r0, MASK
            call emit          ; emit is defined further down
            halt
    emit:   out  POUT, r0
            setb POUT, 0
            ret
    """
    s = await run(dut, program(src))
    assert s.uo == 0xF1, f"expected 0xF1 on the output pins, got {s.uo:#04x}"


@cocotb.test()
async def test_asm_delay_subroutine_timing(dut):
    await start_clock(dut)
    src = """
            call delay
            halt
    delay:  ldi  r0, 200
    again:  wait 2
            djnz r0, again
            ret
    """
    s = await run(dut, program(src))
    # CALL 1 + LDI 1 + 200 x (WAIT 2 + DJNZ 1) + RET 1 + HALT 1
    assert s.cycles == 604, f"expected 604 cycles, got {s.cycles}"


@cocotb.test()
async def test_asm_branch_on_input_pin(dut):
    await start_clock(dut)
    src = """
            skipb PIN_IN, 3, 1   ; pin 3 high -> skip the jump
            jmp  low
            ldi  r1, 0xAA
            halt
    low:    ldi  r1, 0x55
            halt
    """
    words = program(src)
    s = await run(dut, words, ui_in=0b0000_1000)
    assert s.r[1] == 0xAA, "pin 3 high should take the fall-through path"
    s = await run(dut, words, ui_in=0b0000_0000)
    assert s.r[1] == 0x55, "pin 3 low should jump to 'low'"


@cocotb.test()
async def test_asm_org_places_code_at_the_right_address(dut):
    await start_clock(dut)
    src = """
            jmp  main
            .org 10
    main:   ldi  r4, 0x42
            halt
    """
    s = await run(dut, program(src))
    assert s.r[4] == 0x42
    assert s.pc == 11, "halted on the HALT at address 11"


@cocotb.test()
async def test_jumps_calls_and_branches_above_address_127(dut):
    """The 256-word memory: call, jmp, djnz, bz, bc and bnz with targets 128 to 255, same result as the simulator."""
    import sim
    from test_sim import FAR
    await start_clock(dut)
    words = program(FAR)
    cpu = sim.CPU(words)
    assert cpu.run() == "halted"
    s = await run(dut, words, max_cycles=cpu.cycle + 5)
    assert s.r == cpu.regs == [7, 0, 0, 5, 0, 9, 1, 4], (s.r, cpu.regs)
    assert s.pc == cpu.pc and s.cycles == cpu.cycle, (s.pc, cpu.pc, s.cycles, cpu.cycle)
