"""Run every cross-check. Needs sigrok-cli (apt install sigrok-cli) and crccheck (pip install crccheck).
Usage:  python3 tools/crosscheck/run_all.py        (from the repo root)"""
import subprocess, sys, shutil, os, time
here = os.path.dirname(os.path.abspath(__file__))
if not shutil.which("sigrok-cli"): sys.exit("sigrok-cli not found: sudo apt install sigrok-cli")
try: import crccheck
except ImportError: sys.exit("crccheck not found: pip install crccheck")
checks = ["check_uart","check_spi","check_i2c","check_usb","check_usb_stress","check_manchester","check_ws2812","check_can","check_crc"]
failed = []
for c in checks:
    t = time.time()
    r = subprocess.run([sys.executable, os.path.join(here, c + ".py")], capture_output=True, text=True, cwd=here)
    ok = r.returncode == 0
    print(f"{'PASS' if ok else 'FAIL'}  {c:18s} {time.time()-t:5.0f} s")
    if not ok:
        failed.append(c); print((r.stdout + r.stderr)[-1500:])
sys.exit(1 if failed else 0)
