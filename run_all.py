"""Rebuild everything from the raw CSVs: python run_all.py"""
import subprocess
import sys


def run_together(*commands):
    """Run independent commands side by side; stop if any fails."""
    procs = [(c, subprocess.Popen([sys.executable, *c], stdout=subprocess.PIPE, stderr=subprocess.STDOUT))
             for c in commands]
    results = [(c, p.communicate()[0], p.returncode) for c, p in procs]
    for cmd, out, code in results:
        print(f"\n===== {' '.join(cmd)} (exit {code}) =====", flush=True)
        sys.stdout.buffer.write(out)
        sys.stdout.flush()
    if any(code for _, _, code in results):
        sys.exit("A step failed, see above.")


run_together(["analysis/build.py"])                          # everything else reads its output
run_together(["analysis/unit_economics.py"], ["analysis/experiment.py"],
             ["analysis/forecast.py"], ["analysis/verify.py"])
run_together(["report/make_report.py"], ["-m", "pytest", "-q"])
