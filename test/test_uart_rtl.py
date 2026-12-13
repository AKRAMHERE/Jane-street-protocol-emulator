"""UART firmware on the real CPU (RTL). The TX pin is sampled every clock cycle,
decoded as a UART, and compared cycle for cycle with the instruction-level simulator.

Run with the other CPU tests:  make -B -f Makefile.cpu
"""

import os

import cocotb

import asm
import sim
import uartdec
from test_cpu import run, start_clock

EXAMPLES = os.path.join(os.path.dirname(__file__), "..", "examples")


def assemble_file(name):
    path = os.path.join(EXAMPLES, name)
    with open(path) as f:
        return asm.assemble(f.read(), path)[0]


async def transmit_and_check(dut, words, expected):
    await start_clock(dut)
    cpu = sim.CPU(words, strict=True)
    assert cpu.run(3_000_000) == "halted"
    sim_wave = uartdec.waveform(cpu.pin_log, "POUT", 0, cpu.cycle + 1)

    rtl_wave = []
    s = await run(dut, words, max_cycles=cpu.cycle + 5,
                  probe=lambda cycle, d: rtl_wave.append(int(d.uo_out.value) & 1))

    assert s.cycles == cpu.cycle, f"hardware took {s.cycles} cycles, simulator {cpu.cycle}"
    assert rtl_wave == sim_wave, "TX pin differs from the simulator at cycle " + str(
        next(i for i, (a, b) in enumerate(zip(rtl_wave, sim_wave)) if a != b))
    data, problems = uartdec.decode(rtl_wave)
    assert problems == [], problems
    assert data == expected, f"decoded {data!r}, expected {expected!r}"
    return len(rtl_wave)


@cocotb.test()
async def test_uart_hello_on_hardware(dut):
    cycles = await transmit_and_check(dut, assemble_file("uart_hello.asm"), b"Hello\n")
    dut._log.info(f"decoded 'Hello\\n' from the TX pin of the real CPU after {cycles} cycles")


@cocotb.test()
async def test_uart_edge_case_bytes_on_hardware(dut):
    data = bytes([0x00, 0xFF, 0x55, 0xAA, 0x01, 0x80, 0x7F, 0xFE, 0x0F, 0xF0])
    lines = ["        .equ TX_BIT, 0", "        setb POUT, TX_BIT", "        wait 100"]
    for byte in data:
        lines += [f"        ldi r0, {byte}", "        call uart_tx"]
    lines += ["        halt", '        .include "../firmware/uart_tx.asm"']
    words, _ = asm.assemble("\n".join(lines) + "\n", "<uart>", base_dir=EXAMPLES)
    await transmit_and_check(dut, words, data)


@cocotb.test()
async def test_uart_all_256_values_on_hardware(dut):
    source = """
        .equ TX_BIT, 0
        setb POUT, TX_BIT
        wait 100
        ldi  r3, 0
        ldi  r4, 1
send:   mov  r0, r3
        call uart_tx
        add  r3, r4
        bnz  send
        halt
        .include "../firmware/uart_tx.asm"
    """
    words, _ = asm.assemble(source, "<uart>", base_dir=EXAMPLES)
    cycles = await transmit_and_check(dut, words, bytes(range(256)))
    dut._log.info(f"all 256 byte values decoded from the real CPU's TX pin ({cycles} cycles)")
