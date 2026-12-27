"""Gate-level only: give every flip-flop a random power-up value instead of X.

Real silicon powers up with 0s and 1s, never X. A 4-state simulator starts every
flop at X and a loop such as pcf -> instruction -> pc_sel -> pcf can then keep
the X alive even while rst_n is low. Randomising the power-up state tests what
the chip really does."""
import os, random, re
from cocotb.handle import Deposit

def flop_nets(netlist):
    with open(netlist) as f:
        txt = f.read()
    nets = []
    for m in re.finditer(r"sg13cmos5l_df\w+\s+\S+\s*\((.*?)\);", txt, re.S):
        q = re.search(r"\.Q\(([^)]*)\)", m.group(1))
        if q: nets.append(q.group(1).strip())
    return nets

def _child(top, name):
    """A child of the design by name. Escaped names such as \\core_i.cpu_i.pcf[3] need the backslash."""
    try:
        return top[name]                      # cocotb 2.x item syntax
    except Exception:
        return top._id(name, extended=False)  # older cocotb

_done = False

def randomise(dut, netlist, seed=1):
    """Deposit a random 0 or 1 on every flop output. Only once, at power-up: a deposit on a flop
    whose output later stays the same would otherwise keep its fake value for the whole run."""
    global _done
    if _done:
        return 0
    _done = True
    rng = random.Random(seed)
    top = dut.user_project
    n = 0
    for net in flop_nets(netlist):
        m = re.match(r"(.+)\[(\d+)\]$", net)
        try:
            if net.startswith("\\") or not m:
                h = _child(top, net)                                  # whole name, e.g. \core_i.cpu_i.pcf[3]
            else:
                h = _child(top, m.group(1))[int(m.group(2))]          # bus bit, e.g. uo_out[0]
            h.set(Deposit(rng.getrandbits(1))); n += 1
        except Exception:
            pass
    return n
