"""Shared helpers for the independent cross-checks (see docs/crosscheck.md)."""
import os, sys, subprocess, tempfile, array
REPO = str(__import__("pathlib").Path(__file__).resolve().parents[2])
sys.path.insert(0, REPO + "/tools")
import asm, sim
FS = 60_000_000

def build(path):
    return asm.assemble(open(path).read(), path)[0]

def run(path, inputs=(0, 0), max_cycles=200000):
    cpu = sim.CPU(build(path), inputs=inputs)
    why = cpu.run(max_cycles=max_cycles)
    return cpu, why

def port_array(cpu, name, n=None):
    """per-cycle value of POUT / UIO_OUT / UIO_DIR (visible from the logged cycle)"""
    n = n or cpu.cycle + 2
    a = [0] * n
    ev = [(c, v) for (c, nm, v) in cpu.pin_log if nm == name]
    cur, k = 0, 0
    for t in range(n):
        while k < len(ev) and ev[k][0] <= t:
            cur = ev[k][1]; k += 1
        a[t] = cur
    return a

def sigrok(samples8, decoder_args, ann=None, rate=FS):
    """samples8: list of ints 0..255 (bit i = channel Di). Returns the annotation lines."""
    with tempfile.NamedTemporaryFile(suffix=".bin", delete=False) as f:
        f.write(bytes(samples8)); p = f.name
    cmd = ["sigrok-cli", "-I", f"binary:numchannels=8:samplerate={rate}", "-i", p, "-P", decoder_args]
    if ann: cmd += ["-A", ann]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    os.unlink(p)
    return [l for l in r.stdout.splitlines() if l.strip()], r.stderr.strip()
