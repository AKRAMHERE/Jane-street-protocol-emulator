"""Unit tests for sim.py and disasm.py. Run from the repo root:
    python -m unittest discover -s tools -p "test_sim.py" -v
"""

import os
import random
import sys
import unittest

sys.path.insert(0, os.path.dirname(__file__))
import asm
import disasm
import isa
import sim


def run(src, inputs=(0, 0), max_cycles=5000, strict=True):
    words, _ = asm.assemble(src)
    cpu = sim.CPU(words, inputs=inputs, strict=strict)
    reason = cpu.run(max_cycles)
    return cpu, reason


class Basics(unittest.TestCase):
    def test_ldi_mov_and_halt(self):
        cpu, why = run("ldi r1, 0x5A\nmov r2, r1\nhalt")
        self.assertEqual((cpu.regs[1], cpu.regs[2], why, cpu.cycle, cpu.pc), (0x5A, 0x5A, "halted", 3, 2))

    def test_add_flags(self):
        cpu, _ = run("ldi r0, 200\nldi r1, 100\nadd r0, r1\nhalt")
        self.assertEqual((cpu.regs[0], cpu.c, cpu.z), (44, 1, 0))
        cpu, _ = run("ldi r0, 255\nldi r1, 1\nadd r0, r1\nhalt")
        self.assertEqual((cpu.regs[0], cpu.c, cpu.z), (0, 1, 1))

    def test_sub_and_cmp_borrow(self):
        cpu, _ = run("ldi r0, 3\nldi r1, 5\nsub r0, r1\nhalt")
        self.assertEqual((cpu.regs[0], cpu.c, cpu.z), (254, 1, 0))
        cpu, _ = run("ldi r0, 7\nldi r1, 7\ncmp r0, r1\nhalt")
        self.assertEqual((cpu.regs[0], cpu.c, cpu.z), (7, 0, 1))

    def test_logic_sets_z_only(self):
        cpu, _ = run("ldi r0, 255\nldi r1, 1\nadd r0, r1\nldi r2, 0xF0\nldi r3, 0x0F\nand r2, r3\nhalt")
        self.assertEqual((cpu.regs[2], cpu.z, cpu.c), (0, 1, 1), "AND must leave C alone")
        cpu, _ = run("ldi r0, 0xF0\nldi r1, 0x0F\nor r0, r1\nxor r1, r1\nhalt")
        self.assertEqual((cpu.regs[0], cpu.regs[1], cpu.z), (0xFF, 0, 1))

    def test_mov_and_ldi_keep_flags(self):
        cpu, _ = run("ldi r0, 1\nldi r1, 1\nsub r0, r1\nldi r2, 9\nmov r3, r2\nhalt")
        self.assertEqual((cpu.z, cpu.regs[3]), (1, 9))

    def test_shifts(self):
        cpu, _ = run("ldi r0, 0x81\nshl r0\nhalt")
        self.assertEqual((cpu.regs[0], cpu.c), (0x02, 1))
        cpu, _ = run("ldi r0, 0x81\nshr r0\nhalt")
        self.assertEqual((cpu.regs[0], cpu.c), (0x40, 1))

    def test_shift_leaves_z(self):
        cpu, _ = run("ldi r0, 1\nldi r1, 1\nsub r0, r1\nldi r2, 1\nshr r2\nhalt")
        self.assertEqual((cpu.regs[2], cpu.z), (0, 1), "Z stays from the SUB even though the result is 0")


class IO(unittest.TestCase):
    def test_in_reads_both_input_ports(self):
        cpu, _ = run("in r0, PIN_IN\nin r1, UIO_IN\nhalt", inputs=(0xA5, 0x3C))
        self.assertEqual((cpu.regs[0], cpu.regs[1]), (0xA5, 0x3C))

    def test_out_and_readback(self):
        cpu, _ = run("ldi r0, 0x12\nout POUT, r0\nin r1, POUT\nhalt")
        self.assertEqual((cpu.pout, cpu.regs[1]), (0x12, 0x12))

    def test_setb_clrb(self):
        cpu, _ = run("setb POUT, 7\nsetb POUT, 0\nclrb POUT, 7\nhalt")
        self.assertEqual(cpu.pout, 0x01)

    def test_input_and_reserved_ports_ignore_writes(self):
        cpu, _ = run("ldi r0, 0xFF\nout PIN_IN, r0\nout 9, r0\nsetb UIO_IN, 1\nin r1, 9\nhalt", inputs=(0, 0))
        self.assertEqual((cpu.pout, cpu.uout, cpu.udir, cpu.regs[1], cpu.pin_log), (0, 0, 0, 0, []))

    def test_skipb(self):
        src = "skipb PIN_IN, 2, {lvl}\nldi r0, 1\nldi r1, 2\nhalt"
        cpu, _ = run(src.format(lvl=1), inputs=(0b100, 0))
        self.assertEqual((cpu.regs[0], cpu.regs[1], cpu.cycle), (0, 2, 3))
        cpu, _ = run(src.format(lvl=1), inputs=(0, 0))
        self.assertEqual((cpu.regs[0], cpu.regs[1], cpu.cycle), (1, 2, 4))
        cpu, _ = run(src.format(lvl=0), inputs=(0, 0))
        self.assertEqual((cpu.regs[0], cpu.regs[1]), (0, 2))

    def test_pin_log_is_visible_one_cycle_later(self):
        cpu, _ = run("nop\nnop\nsetb POUT, 0\nhalt")
        self.assertEqual(cpu.pin_log, [(3, "POUT", 1)])

    def test_inputs_can_change_with_time(self):
        # pin 0 goes high at cycle 5 and reaches the CPU at cycle 7 (two flip-flops). SKIPB runs at
        # cycles 0, 2, 4, 6 (low) and 8 (high), so HALT executes at cycle 9: 10 cycles in total.
        cpu, _ = run("again: skipb PIN_IN, 0, 1\njmp again\nhalt", inputs=lambda c: (1 if c >= 5 else 0, 0))
        self.assertEqual(cpu.cycle, 10)

    def test_a_read_returns_the_pins_of_two_cycles_earlier(self):
        cpu, _ = run("wait 20\nin r0, PIN_IN\nin r1, UIO_IN\nhalt", inputs=lambda c: (c, 100 + c))
        self.assertEqual(cpu.regs[:2], [18, 119])           # executed at cycles 20 and 21


class Control(unittest.TestCase):
    def test_wait_takes_n_cycles(self):
        for n, expect in [(0, 1), (1, 1), (2, 2), (7, 7), (255, 255)]:
            cpu, _ = run(f"wait {n}\nhalt")
            self.assertEqual(cpu.cycle, expect + 1, n)

    def test_djnz_loop_and_wrap(self):
        cpu, _ = run("ldi r0, 4\nldi r1, 0\nldi r2, 1\nl: add r1, r2\ndjnz r0, l\nhalt")
        self.assertEqual((cpu.regs[1], cpu.cycle), (4, 12))
        cpu, _ = run("ldi r0, 0\nldi r2, 1\nl: add r1, r2\ndjnz r0, l\nhalt")
        self.assertEqual(cpu.regs[0], 0)
        self.assertEqual(cpu.cycle, 2 + 256 * 2 + 1, "counter 0 wraps to 255 and the loop runs 256 times")

    def test_djnz_keeps_flags(self):
        cpu, _ = run("ldi r0, 1\nldi r1, 1\nsub r0, r1\nldi r3, 1\ndjnz r3, 0\nhalt")
        self.assertEqual((cpu.z, cpu.c), (1, 0))

    def test_branches(self):
        cpu, _ = run("ldi r0, 1\nldi r1, 1\ncmp r0, r1\nbz yes\nldi r2, 1\nyes: halt")
        self.assertEqual(cpu.regs[2], 0)
        cpu, _ = run("ldi r0, 1\nldi r1, 2\ncmp r0, r1\nbnz yes\nldi r2, 1\nyes: halt")
        self.assertEqual(cpu.regs[2], 0)
        cpu, _ = run("ldi r0, 1\nldi r1, 2\ncmp r0, r1\nbc yes\nldi r2, 1\nyes: halt")
        self.assertEqual(cpu.regs[2], 0, "1 - 2 borrows")
        cpu, _ = run("ldi r0, 2\nldi r1, 1\ncmp r0, r1\nbc yes\nldi r2, 1\nyes: halt")
        self.assertEqual(cpu.regs[2], 1, "2 - 1 does not borrow")

    def test_reserved_branch_condition_never_jumps(self):
        cpu = sim.CPU([(0xB << 12) | (3 << 10) | 5, isa.ldi(0, 7), isa.halt()])
        cpu.run()
        self.assertEqual(cpu.regs[0], 7)

    def test_call_ret_and_nesting(self):
        src = "call a\nhalt\na: call b\nldi r1, 1\nret\nb: ldi r0, 5\nret"
        cpu, _ = run(src)
        self.assertEqual((cpu.regs[0], cpu.regs[1], cpu.pc), (5, 1, 1))

    def test_stack_depth_wraps_after_four(self):
        # 0: call a   1: halt   2: a: call b   3: ret   4: b: call c   5: ret
        # 6: c: call d   7: ret   8: d: call e   9: ret   10: e: ret
        # The 5th nested call overwrites the oldest return address (1, back to the
        # main program), so the last RET goes to 9 instead of 1.
        src = "call a\nhalt\na: call b\nret\nb: call c\nret\nc: call d\nret\nd: call e\nret\ne: ret"
        cpu = sim.CPU(asm.assemble(src)[0])
        for _ in range(5):
            cpu.step()
        self.assertEqual(cpu.stack, [9, 3, 5, 7])
        self.assertEqual(cpu.sp, 1)
        for _ in range(5):
            cpu.step()
        self.assertEqual(cpu.pc, 9, "returned to the overwritten address, not to the halt at 1")

    def test_reserved_opcodes_and_func7_are_nops(self):
        for word in (0xD123, 0xE000, 0xFFFF, 0x0003, 0x0FF0, isa.nop(), (0x2 << 12) | (7 << 3) | (1 << 9)):
            cpu = sim.CPU([word, isa.halt()])
            cpu.regs[1] = 5
            cpu.run()
            self.assertEqual((cpu.cycle, cpu.regs[1], cpu.z, cpu.c), (2, 5, 0, 0), hex(word))

    def test_ret_ignores_unused_bits(self):
        cpu = sim.CPU([isa.call(3), isa.halt(), 0, 0x0FF1])
        cpu.run()
        self.assertEqual(cpu.pc, 1)

    def test_pc_wraps_at_256(self):
        cpu = sim.CPU([isa.jmp(255)])
        cpu.imem[255] = isa.ldi(0, 9)
        cpu.step()
        cpu.step()
        self.assertEqual((cpu.regs[0], cpu.pc), (9, 0), "after address 255 the pc wraps to 0")

    def test_strict_ret_on_empty_stack_is_an_error(self):
        with self.assertRaises(sim.SimError):
            run("ret")

FAR = """
            ldi  r0, 0
            call fn                 ; call to 200
            ldi  r2, 3
    lo:     djnz r2, lo
            jmp  hi                 ; jump to 210
    done:   halt
            .org 200
    fn:     ldi  r0, 7
            ret
            .org 210
    hi:     ldi  r3, 5
            ldi  r4, 3
    spin3:  djnz r4, spin3          ; djnz to its own address (213)
            cmp  r3, r3
            bz   z                  ; bz to 218
            halt
            .org 218
    z:      ldi  r5, 9
            ldi  r6, 1
            cmp  r6, r5             ; 1 < 9: carry set
            bc   far_c              ; bc to 225
            halt
            .org 225
    far_c:  ldi  r7, 4
            bnz  back               ; bnz to a low address (the flag is still set from the cmp)
            halt
    back:   jmp  done
"""


class FarTargets(unittest.TestCase):
    def test_every_jump_kind_above_127(self):
        words = asm.assemble(FAR)[0]
        cpu = sim.CPU(words)
        self.assertEqual(cpu.run(), "halted")
        self.assertEqual(cpu.regs, [7, 0, 0, 5, 0, 9, 1, 4])
        self.assertEqual(cpu.pc, words.index(isa.halt()))
        self.assertLess(cpu.pc, 128)
        self.assertTrue(any((w >> 12) in (0x9, 0xA, 0xB, 0xC) and (w & 0xFF) >= 128 for w in words))


class RunReasons(unittest.TestCase):
    def test_reasons(self):
        self.assertEqual(run("halt")[1], "halted")
        self.assertEqual(run("l: jmp l")[1], "spin")
        self.assertEqual(run("l: nop\njmp l", max_cycles=50)[1], "max_cycles")

    def test_unused_memory_spins_instead_of_running_garbage(self):
        self.assertEqual(run("nop")[1], "spin")

    def test_oversize_program_rejected(self):
        with self.assertRaises(sim.SimError):
            sim.CPU([0] * 257)

    def test_trace_lines(self):
        cpu = sim.CPU(asm.assemble("ldi r1, 3\nsetb POUT, 2\nhalt")[0])
        cpu.trace = []
        cpu.run()
        self.assertEqual(len(cpu.trace), 3)
        self.assertIn("r1=0x03", cpu.trace[0])
        self.assertIn("POUT=0x04", cpu.trace[1])


class Disassembler(unittest.TestCase):
    def test_known_words(self):
        for word, text in [(isa.ldi(2, 7), "ldi r2, 7"), (isa.out(isa.POUT, 3), "out POUT, r3"),
                           (isa.skipb(0, 5, 0), "skipb PIN_IN, 5, 0"), (isa.bnz(9), "bnz 9"),
                           (isa.in_(1, 17), "in r1, 17"), (0xD000, "nop")]:
            self.assertEqual(disasm.disassemble(word), text)

    def test_every_word_round_trips_to_identical_behaviour(self):
        """For all 65536 words: assemble(disassemble(w)) must act exactly like w."""
        rng = random.Random(1)
        for word in range(0x10000):
            text = disasm.disassemble(word)
            twin = asm.assemble(text)[0][0]
            state = [rng.randrange(256) for _ in range(8)]
            ins = (rng.randrange(256), rng.randrange(256))
            flags = (rng.randrange(2), rng.randrange(2))
            pc = rng.randrange(256)
            snaps = []
            for w in (word, twin):
                cpu = sim.CPU([0] * 0, inputs=ins)
                cpu.imem[pc] = w
                cpu.regs, cpu.z, cpu.c, cpu.pc = list(state), flags[0], flags[1], pc
                cpu.stack, cpu.sp = [1, 2, 3, 4], 2
                cpu.pout, cpu.uout, cpu.udir = 0x11, 0x22, 0x33
                cpu.step()
                snaps.append((cpu.regs, cpu.z, cpu.c, cpu.pc, cpu.cycle, cpu.sp,
                              cpu.pout, cpu.uout, cpu.udir, cpu.halted))
            self.assertEqual(snaps[0], snaps[1], f"{word:04x} -> '{text}'")


if __name__ == "__main__":
    unittest.main()
