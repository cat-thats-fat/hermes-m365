import argparse
import subprocess
import sys

p = argparse.ArgumentParser()
p.add_argument("phase", choices=["red", "green"])
p.add_argument("nodeid")
a = p.parse_args()
r = subprocess.run([sys.executable, "-I", "-m", "pytest", "-q", a.nodeid], check=False)
if a.phase == "red":
    if r.returncode not in (1, 2):
        raise SystemExit(f"Expected assertion/import failure; got {r.returncode}")
    print("RED observed; inspect failure for intended missing behavior.")
else:
    if r.returncode:
        raise SystemExit(r.returncode)
    print("GREEN verified.")
