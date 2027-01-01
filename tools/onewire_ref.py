"""Independent 1-Wire timing, open-drain and CRC-8/Maxim reference utilities."""
from dataclasses import dataclass
CLOCK_HZ=60_000_000
TICKS_PER_US=60
@dataclass(frozen=True)
class Timing:
    reset_low_min:int=480*TICKS_PER_US
    presence_wait_min:int=15*TICKS_PER_US
    presence_wait_max:int=60*TICKS_PER_US
    presence_low_min:int=60*TICKS_PER_US
    presence_low_max:int=240*TICKS_PER_US
    slot_min:int=60*TICKS_PER_US
    slot_max:int=120*TICKS_PER_US
    write1_low_min:int=1*TICKS_PER_US
    write1_low_max:int=15*TICKS_PER_US
    write0_low_min:int=60*TICKS_PER_US
    write0_low_max:int=120*TICKS_PER_US
    read_sample_min:int=1*TICKS_PER_US
    read_sample_max:int=15*TICKS_PER_US
    recovery_min:int=1*TICKS_PER_US
T=Timing()
def resolve(master_release:bool,slave_release:bool)->int:
    """Wired-AND line: high only when master and slave both release."""
    return int(master_release and slave_release)
def encode_write_bit(bit:int,low_ticks:int,slot_ticks:int):
    if bit not in (0,1): raise ValueError('bit must be 0 or 1')
    if not T.slot_min<=slot_ticks<=T.slot_max: raise ValueError('slot outside standard-speed range')
    if not 0<=low_ticks<slot_ticks: raise ValueError('invalid low duration')
    limits=(T.write1_low_min,T.write1_low_max) if bit else (T.write0_low_min,T.write0_low_max)
    if not limits[0]<=low_ticks<=limits[1]: raise ValueError('low pulse outside bit-specific range')
    if slot_ticks-low_ticks<T.recovery_min: raise ValueError('recovery too short')
    return [(0,low_ticks),(1,slot_ticks-low_ticks)]
def encode_write_byte(value:int,low0=60*TICKS_PER_US,low1=6*TICKS_PER_US,slot=70*TICKS_PER_US):
    if not 0<=value<=255: raise ValueError('byte must be 0..255')
    slots=[]
    for i in range(8):
        bit=(value>>i)&1
        low=low1 if bit else low0
        transitions=encode_write_bit(bit,low,slot)
        # Return one (low_ticks, high_ticks) pair per bit, matching
        # decode_write_slots()'s input format.
        slots.append((transitions[0][1],transitions[1][1]))
    return slots
def decode_write_slots(slots):
    if len(slots)!=8: raise ValueError('exactly eight slots required')
    value=0
    for i,(low,high) in enumerate(slots):
        total=low+high
        if not T.slot_min<=total<=T.slot_max: raise ValueError(f'slot {i}: total outside range')
        if T.write1_low_min<=low<=T.write1_low_max: bit=1
        elif T.write0_low_min<=low<=T.write0_low_max: bit=0
        else: raise ValueError(f'slot {i}: invalid low duration')
        if high<T.recovery_min: raise ValueError(f'slot {i}: recovery too short')
        value|=bit<<i
    return value
def check_reset(low_ticks:int)->bool:
    return T.reset_low_min<=low_ticks<=960*TICKS_PER_US
def check_presence(reset_release_tick:int,falling_tick:int,rising_tick:int)->bool:
    delay=falling_tick-reset_release_tick; width=rising_tick-falling_tick
    return T.presence_wait_min<=delay<=T.presence_wait_max and T.presence_low_min<=width<=T.presence_low_max
def crc8_maxim(data:bytes)->int:
    """Dallas/Maxim reflected CRC-8, polynomial 0x8C, initial value zero."""
    crc=0
    for byte in data:
        for _ in range(8):
            mix=(crc^byte)&1; crc>>=1
            if mix: crc^=0x8C
            byte>>=1
    return crc
def make_rom(family:int,serial:bytes)->bytes:
    if not 0<=family<=255 or len(serial)!=6: raise ValueError('family must be one byte and serial exactly six bytes')
    payload=bytes([family])+serial
    return payload+bytes([crc8_maxim(payload)])
def verify_rom(rom:bytes)->bool:
    return len(rom)==8 and crc8_maxim(rom)==0
