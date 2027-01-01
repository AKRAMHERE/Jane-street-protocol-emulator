"""Adversarial unit tests for the independent 1-Wire reference oracle."""
import itertools,unittest
from onewire_ref import T,TICKS_PER_US,resolve,encode_write_byte,decode_write_slots,encode_write_bit,check_reset,check_presence,crc8_maxim,make_rom,verify_rom
class OpenDrain(unittest.TestCase):
 def test_truth_table(self): self.assertEqual([resolve(a,b) for a,b in itertools.product((False,True),repeat=2)],[0,0,0,1])
 def test_either_side_can_pull_low(self): self.assertEqual(resolve(False,True),0); self.assertEqual(resolve(True,False),0)
 def test_only_both_release_is_high(self): self.assertEqual(resolve(True,True),1); self.assertEqual(resolve(False,False),0)
class Slots(unittest.TestCase):
 def test_all_256_bytes(self):
  for n in range(256): self.assertEqual(decode_write_slots(encode_write_byte(n)),n)
 def test_patterns(self):
  for n in (0,255,1,128,170,85,150,105): self.assertEqual(decode_write_slots(encode_write_byte(n)),n)
 def test_invalid_write_one_pulse(self):
  for low in (0,59,901):
   with self.assertRaises(ValueError): encode_write_bit(1,low,4200)
 def test_invalid_write_zero_pulse(self):
  for low in (3599,7201):
   with self.assertRaises(ValueError): encode_write_bit(0,low,7200)
 def test_invalid_slot_period(self):
  for slot in (3599,7201):
   with self.assertRaises(ValueError): encode_write_bit(1,60,slot)
class Presence(unittest.TestCase):
 def test_reset_boundary(self): self.assertTrue(check_reset(480*TICKS_PER_US)); self.assertFalse(check_reset(480*TICKS_PER_US-1))
 def test_presence_window(self):
  self.assertTrue(check_presence(0,15*TICKS_PER_US,75*TICKS_PER_US))
  self.assertFalse(check_presence(0,14*TICKS_PER_US,75*TICKS_PER_US))
  self.assertFalse(check_presence(0,15*TICKS_PER_US,256*TICKS_PER_US))
class CRC(unittest.TestCase):
 def test_maxim_check_vector(self): self.assertEqual(crc8_maxim(b'123456789'),0xA1)
 def test_rom_crc_and_corruption(self):
  for family in (1,16,40,66,127):
   for serial in (bytes(6),bytes([1,2,3,4,5,6])):
    rom=make_rom(family,serial); self.assertTrue(verify_rom(rom)); self.assertFalse(verify_rom(rom[:-1]+bytes([rom[-1]^1])))
if __name__=='__main__': unittest.main()
