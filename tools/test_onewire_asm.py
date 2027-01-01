"""Assembler checks for the 1-Wire firmware and example."""
import os,sys,unittest
ROOT=os.path.dirname(os.path.dirname(__file__)); sys.path.insert(0,os.path.join(ROOT,'tools')); import asm
class Assembly(unittest.TestCase):
 def test_firmware(self):
  p=os.path.join(ROOT,'firmware','onewire.asm')
  with open(p) as f: words,_=asm.assemble(f.read(),p)
  self.assertGreater(len(words),0); self.assertLessEqual(len(words),256)
 def test_example(self):
  p=os.path.join(ROOT,'examples','onewire_read_rom.asm')
  with open(p) as f: words,_=asm.assemble(f.read(),p)
  self.assertGreater(len(words),0); self.assertLessEqual(len(words),256)
if __name__=='__main__': unittest.main()
