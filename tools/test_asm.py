"""Unit tests for the assembler. Run from the repo root:  python -m unittest discover -s tools -p "test_asm.py" -v"""

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(__file__))
import asm
import isa


def words(src):
    return asm.assemble(src)[0]


def errors(src):
    try:
        asm.assemble(src, "t.asm")
    except asm.AsmError as e:
        return e.errors
    return []


class EveryInstruction(unittest.TestCase):
    """Each mnemonic must produce exactly what the isa.py encoder produces."""

    CASES = [
        ("nop", isa.nop()), ("ret", isa.ret()), ("halt", isa.halt()),
        ("ldi r3, 0xA5", isa.ldi(3, 0xA5)), ("mov r1, r6", isa.mov(1, 6)),
        ("add r2, r5", isa.add(2, 5)), ("sub r7, r0", isa.sub(7, 0)),
        ("and r1, r2", isa.and_(1, 2)), ("or r3, r4", isa.or_(3, 4)),
        ("xor r5, r6", isa.xor(5, 6)), ("cmp r0, r7", isa.cmp_(0, 7)),
        ("shl r4", isa.shl(4)), ("shr r4", isa.shr(4)),
        ("in r2, PIN_IN", isa.in_(2, isa.PIN_IN)), ("in r2, 31", isa.in_(2, 31)),
        ("out POUT, r5", isa.out(isa.POUT, 5)),
        ("setb UIO_OUT, 7", isa.setb(isa.UIO_OUT, 7)),
        ("clrb UIO_DIR, 3", isa.clrb(isa.UIO_DIR, 3)),
        ("skipb PIN_IN, 2, 1", isa.skipb(0, 2, 1)),
        ("skipb PIN_IN, 2, 0", isa.skipb(0, 2, 0)),
        ("wait 255", isa.wait(255)), ("wait 0", isa.wait(0)),
        ("djnz r6, 0", isa.djnz(6, 0)), ("jmp 127", isa.jmp(127)), ("jmp 255", isa.jmp(255)), ("call 200", isa.call(200)),
        ("bz 5", isa.bz(5)), ("bnz 5", isa.bnz(5)), ("bc 5", isa.bc(5)),
        ("call 9", isa.call(9)),
    ]

    def test_all(self):
        for text, expected in self.CASES:
            with self.subTest(text):
                self.assertEqual(words(text), [expected])

    def test_every_mnemonic_is_covered(self):
        covered = {t.split()[0] for t, _ in self.CASES}
        self.assertEqual(covered, set(asm.INSTRUCTIONS))


class Syntax(unittest.TestCase):
    def test_case_insensitive_mnemonics_and_registers(self):
        self.assertEqual(words("LDI R1, 5"), words("ldi r1, 5"))

    def test_number_formats(self):
        self.assertEqual(words("ldi r0, 0x10\nldi r0, 0b10000\nldi r0, 16"), [isa.ldi(0, 16)] * 3)

    def test_negative_immediate_is_twos_complement(self):
        self.assertEqual(words("ldi r0, -1"), [isa.ldi(0, 0xFF)])
        self.assertEqual(words("ldi r0, -128"), [isa.ldi(0, 0x80)])

    def test_comments_and_blank_lines(self):
        self.assertEqual(words("; only a comment\n\n   \nnop ; trailing\n"), [isa.nop()])

    def test_equ_and_sums(self):
        src = ".equ BASE, 10\n.equ NEXT, BASE+1\nldi r0, NEXT\nldi r1, BASE-2\nldi r2, NEXT+0x10"
        self.assertEqual(words(src), [isa.ldi(0, 11), isa.ldi(1, 8), isa.ldi(2, 27)])

    def test_equ_for_bit_and_port(self):
        self.assertEqual(words(".equ TX, 4\nsetb POUT, TX"), [isa.setb(isa.POUT, 4)])


class Labels(unittest.TestCase):
    def test_backward_and_forward(self):
        src = "top: nop\n jmp end\n jmp top\nend: halt"
        self.assertEqual(words(src), [isa.nop(), isa.jmp(3), isa.jmp(0), isa.halt()])

    def test_label_on_its_own_line(self):
        self.assertEqual(words("loop:\n  nop\n  jmp loop"), [isa.nop(), isa.jmp(0)])

    def test_two_labels_one_address(self):
        self.assertEqual(words("a: b: nop\njmp a\njmp b"), [isa.nop(), isa.jmp(0), isa.jmp(0)])

    def test_label_arithmetic(self):
        self.assertEqual(words("nop\nx: nop\njmp x+1\njmp x-1"), [0, 0, isa.jmp(2), isa.jmp(0)])

    def test_djnz_and_branches_use_labels(self):
        src = "l: djnz r1, l\nbz l\nbnz l\nbc l\ncall l"
        self.assertEqual(words(src), [isa.djnz(1, 0), isa.bz(0), isa.bnz(0), isa.bc(0), isa.call(0)])

    def test_org_fills_gap_with_nop(self):
        self.assertEqual(words("halt\n.org 3\nldi r0, 1"), [isa.halt(), 0, 0, isa.ldi(0, 1)])

    def test_label_after_org(self):
        w = words("nop\n.org 4\nx: halt\njmp x")
        self.assertEqual(w[4:], [isa.halt(), isa.jmp(4)])


class Errors(unittest.TestCase):
    def assertError(self, src, fragment, line=None):
        errs = errors(src)
        self.assertTrue(errs, f"no error for: {src!r}")
        joined = "\n".join(errs)
        self.assertIn(fragment, joined)
        if line is not None:
            self.assertIn(f"t.asm:{line}:", joined)

    def test_unknown_instruction(self):
        self.assertError("nop\nfoo r1", "unknown instruction 'foo'", 2)

    def test_unknown_name(self):
        self.assertError("jmp nowhere", "unknown name 'nowhere'", 1)

    def test_wrong_operand_count(self):
        self.assertError("add r1", "takes 2 operand(s), got 1", 1)
        self.assertError("nop r1", "takes 0 operand(s), got 1", 1)

    def test_bad_register(self):
        self.assertError("mov r8, r1", "expected a register", 1)
        self.assertError("mov 3, r1", "expected a register", 1)

    def test_out_of_range(self):
        self.assertError("ldi r0, 256", "imm8 must be", 1)
        self.assertError("ldi r0, -129", "imm8 must be", 1)
        self.assertError("setb POUT, 8", "bit must be", 1)
        self.assertError("in r0, 32", "port must be", 1)
        self.assertError("skipb PIN_IN, 0, 2", "level must be", 1)
        self.assertError("wait 256", "n must be", 1)
        self.assertError("jmp 256", "addr must be", 1)

    def test_duplicate_label(self):
        self.assertError("a: nop\na: nop", "'a' is already defined (first defined at line 1)", 2)

    def test_label_cannot_shadow_port_register_or_instruction(self):
        self.assertError("POUT: nop", "already defined", 1)
        self.assertError("r3: nop", "cannot be a label", 1)
        self.assertError("wait: nop", "cannot be a label", 1)

    def test_equ_problems(self):
        self.assertError(".equ X", ".equ needs a name and a value", 1)
        self.assertError(".equ X, later\n.equ later, 1", "unknown name 'later'", 1)

    def test_org_problems(self):
        self.assertError(".org 300", ".org address must be", 1)
        self.assertError("nop\nnop\n.org 1", "backwards", 3)

    def test_unknown_directive(self):
        self.assertError(".data 1", "unknown directive", 1)

    def test_program_too_long(self):
        self.assertError("nop\n" * 257, "longer than the 256-word", 257)
        self.assertEqual(len(words("nop\n" * 256)), 256)

    def test_reports_all_errors_not_just_first(self):
        errs = errors("foo\nbar\nldi r0, 999")
        self.assertEqual(len(errs), 3)

    def test_garbage_expression(self):
        self.assertError("ldi r0, 1+", "cannot read", 1)
        self.assertError("ldi r0, ++1", "cannot read", 1)
        self.assertError("ldi r0, $5", "cannot read", 1)


class Outputs(unittest.TestCase):
    def test_hex_format(self):
        self.assertEqual(asm.format_hex([0x1a05, 0x0002]), "1a05\n0002\n")

    def test_listing_shows_address_word_and_source(self):
        _, lines = asm.assemble("; hi\nstart: ldi r0, 5\n")
        listing = asm.format_listing(lines).splitlines()
        self.assertTrue(listing[1].startswith("000  1005"))
        self.assertIn("start: ldi r0, 5", listing[1])

    def test_example_program_assembles(self):
        path = os.path.join(os.path.dirname(__file__), "..", "examples", "blink.asm")
        with open(path) as f:
            w, _ = asm.assemble(f.read(), path)
        self.assertEqual(w[0], isa.setb(isa.POUT, 0))
        self.assertEqual(w[-1], isa.ret())
        self.assertEqual(len(w), 9)


class Include(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)

    def write(self, name, text):
        path = os.path.join(self.dir.name, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(text)
        return path

    def build(self, main_text):
        path = self.write("main.asm", main_text)
        return asm.assemble(main_text, path)[0]

    def failures(self, main_text):
        path = self.write("main.asm", main_text)
        try:
            asm.assemble(main_text, path)
        except asm.AsmError as e:
            return e.errors
        return []

    def test_included_code_is_inserted_where_the_directive_is(self):
        self.write("lib.asm", "sub1: ldi r1, 7\n ret\n")
        w = self.build('call sub1\nhalt\n.include "lib.asm"\n')
        self.assertEqual(w, [isa.call(2), isa.halt(), isa.ldi(1, 7), isa.ret()])

    def test_constants_and_labels_cross_files_both_ways(self):
        self.write("lib.asm", "lib_start: ldi r0, MAGIC\n jmp main_end\n")
        w = self.build(".equ MAGIC, 9\n.include \"lib.asm\"\nmain_end: halt\n")
        self.assertEqual(w, [isa.ldi(0, 9), isa.jmp(2), isa.halt()])

    def test_nested_includes_are_relative_to_the_including_file(self):
        self.write("fw/a.asm", '.include "sub/b.asm"\n')
        self.write("fw/sub/b.asm", "nop\n")
        self.assertEqual(self.build('.include "fw/a.asm"\nhalt\n'), [isa.nop(), isa.halt()])

    def test_same_file_may_be_included_twice_in_a_row_if_labels_do_not_clash(self):
        self.write("one.asm", "nop\n")
        self.assertEqual(self.build('.include "one.asm"\n.include "one.asm"\n'), [0, 0])

    def test_errors_name_the_included_file_and_line(self):
        self.write("lib.asm", "nop\nfoo r1\n")
        errs = self.failures('.include "lib.asm"\nhalt\n')
        self.assertEqual(len(errs), 1)
        self.assertTrue(errs[0].startswith("lib.asm:2: unknown instruction 'foo'"), errs)

    def test_duplicate_label_across_files_names_both_places(self):
        self.write("lib.asm", "dup: nop\n")
        main = self.write("main.asm", "")
        errs = self.failures('dup: nop\n.include "lib.asm"\n')
        self.assertEqual(errs, [f"lib.asm:1: 'dup' is already defined (first defined at {main} line 1)"])

    def test_missing_file(self):
        main = self.write("main.asm", "")
        errs = self.failures('.include "nothing.asm"\n')
        self.assertEqual(len(errs), 1)
        self.assertTrue(errs[0].startswith(f"{main}:1: cannot read 'nothing.asm'"), errs)

    def test_include_cycle(self):
        self.write("a.asm", '.include "b.asm"\n')
        self.write("b.asm", '.include "a.asm"\n')
        errs = self.failures('.include "a.asm"\n')
        self.assertTrue(any("includes itself" in e for e in errs), errs)

    def test_commented_out_include_is_ignored(self):
        self.assertEqual(self.build('; .include "nothing.asm"\nnop\n'), [isa.nop()])

    def test_shipped_firmware_library_assembles(self):
        root = os.path.join(os.path.dirname(__file__), "..")
        for rel in ("examples/uart_hello.asm",):
            path = os.path.join(root, rel)
            with open(path) as f:
                words, _ = asm.assemble(f.read(), path)
            self.assertLessEqual(len(words), 256, rel)


if __name__ == "__main__":
    unittest.main()
