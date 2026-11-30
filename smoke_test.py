"""End-to-end check: run the real demo once and verify both files land in Box.

With ./start.sh running, in another terminal:
    uv run python smoke_test.py          # PORT=... if you changed it
Takes about a minute (a real sandbox, a real model call, real Box).
"""

import json
import os
import subprocess
import sys
import time
import urllib.request

BASE = f"http://127.0.0.1:{os.environ.get('PORT', '8000')}"

try:
    urllib.request.urlopen(BASE + "/", timeout=5)
except Exception:  # noqa: BLE001
    sys.exit(f"Demo server not reachable at {BASE}. Start it with ./start.sh first.")

subprocess.run([sys.executable, "seed_box.py"], check=True)

t0 = time.time()
events = []
with urllib.request.urlopen(BASE + "/api/run?prompt=", timeout=900) as r:
    for raw in r:
        line = raw.decode().strip()
        if line.startswith("data: "):
            events.append(json.loads(line[6:]))

kinds = {e["event"] for e in events}
synced = [e for e in events if e["event"] == "box_synced"]
errors = [e.get("message", "") for e in events if e["event"] == "error"]
checks = [
    ("Box folder mounted in the sandbox", "mounted" in kinds),
    ("agent wrote and ran code", "code" in kinds and "step_done" in kinds),
    ("chart and summary written to /mnt/box/Reviewed", {"box_file_image", "box_file_text"} <= kinds),
    ("both files confirmed in Box", bool(synced) and synced[-1].get("complete") is True),
]
for name, ok in checks:
    print(f"[{'PASS' if ok else 'FAIL'}] {name}")
if errors:
    print("errors:", *errors, sep="\n  ")
print(f"\n{time.time() - t0:.0f}s, files in Box: {synced[-1]['files'] if synced else []}")
subprocess.run([sys.executable, "seed_box.py"], capture_output=True)  # leave the folder clean
sys.exit(0 if all(ok for _, ok in checks) else 1)
