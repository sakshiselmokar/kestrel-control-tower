#!/usr/bin/env python3
"""One-command local setup and launch. Assessment files stay outside the repo."""
from pathlib import Path
import subprocess
import sys
import venv

ROOT=Path(__file__).resolve().parent


def main():
    if sys.version_info<(3,12):raise SystemExit('Use Python 3.12 or newer.')
    if not any(arg in ('--pack','--db') for arg in sys.argv[1:]):
        raise SystemExit('Usage: python3 start.py --pack /path/to/FDE_Assignment_Pack_Kestrel_v1.1')
    python=ROOT/'.venv/bin/python'
    if not python.exists():
        print('Creating an isolated Python environment…',flush=True)
        venv.EnvBuilder(with_pip=True).create(ROOT/'.venv')
    check=subprocess.run([str(python),'-c',"import fastapi,uvicorn;assert fastapi.__version__=='0.165.0' and uvicorn.__version__=='0.55.0'"],capture_output=True)
    if check.returncode:
        print('Installing dependencies for the supplied mock freight API…',flush=True)
        subprocess.run([str(python),'-m','pip','install','--disable-pip-version-check','-r',str(ROOT/'requirements.txt')],check=True)
    try:
        result=subprocess.run([str(python),str(ROOT/'run.py'),*sys.argv[1:]],cwd=ROOT)
        raise SystemExit(result.returncode)
    except KeyboardInterrupt:pass


if __name__=='__main__':main()
