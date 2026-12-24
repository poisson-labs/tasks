"""Look in unpacked artifacts for an upload token: any 12 characters of it in a row, and the `pypi-` token shape.

usage: python -I scripts/release/scan_token.py NAME ENV_FILE FOLDER [FOLDER ...]

NAME is the variable to read from ENV_FILE (PYPI_API_TOKEN for the real index, TESTPYPI_API_TOKEN for the test one).
A release needs neither.  When ENV_FILE holds no such token, only the `pypi-` shape is looked for, and the first line says so.
key_scan.py knows only MODEL_API_KEY; this covers an upload token.
Reads the one NAME= line in memory.  Prints file names, line numbers and counts, never a value.
Exit 1 on any hit.
"""
import re
import sys
from pathlib import Path

RUN = 12
SHAPE = re.compile(r"\bpypi-[A-Za-z0-9_\-]{12,}")

name, env = sys.argv[1], Path(sys.argv[2])
value = next((line.split("=", 1)[1].strip().strip("\"'") for line in env.read_text().splitlines()
              if line.startswith(name + "=")), "")
runs = {value[i:i + RUN] for i in range(len(value) - RUN + 1)}
if value:
    print(f"# {name}: present, {len(value)} characters, {len(runs)} distinct {RUN}-character runs (value not shown)")
else:
    print(f"# {name}: not in {env}, so only the pypi- token shape is looked for")

hits = 0
for folder in map(Path, sys.argv[3:]):
    files = sorted(p for p in folder.rglob("*") if p.is_file())
    for path in files:
        text = path.read_bytes().decode("utf-8", errors="replace")
        for n, line in enumerate(text.splitlines(), start=1):
            if any(run in line for run in runs):
                hits += 1
                print(f"HIT  {folder.name}/{path.relative_to(folder)}:{n}  {RUN} characters of the token in a row")
            if SHAPE.search(line):
                hits += 1
                print(f"HIT  {folder.name}/{path.relative_to(folder)}:{n}  pypi- token shape")
    print(f"# {folder.name}: {len(files)} files scanned")
print(f"# {hits} hits")
sys.exit(1 if hits else 0)
