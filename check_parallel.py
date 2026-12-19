"""Run two fresh Lab samples alongside one another on the same PC."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time


def run(exe, source, parent):
    folder = Path(tempfile.mkdtemp(dir=parent, prefix="parallel-"))
    start = time.monotonic()
    result = subprocess.run([exe, source, folder], cwd=folder,
                            capture_output=True, timeout=160, text=True,
                            encoding="utf-8", errors="replace")
    end = time.monotonic()
    print(folder, result.stdout, result.stderr, sep="\n", flush=True)
    result.check_returncode()
    sample, = folder.glob("rust-*")
    ports = [int(n) for n in re.findall(r"serve pid=\d+ port=(\d+)", result.stdout)]
    assert len(ports) == 2
    for stage in ("vwcheck-create", "vwcheck-restore"):
        path = sample / stage
        records = [json.loads(line) for line in (path / "play.log").read_bytes().splitlines()]
        final = records[-1]
        alice, bob = final["players"]
        assert [alice["room"], bob["room"]] == ["Lobby", "Gallery"]
        assert [bob["x"], bob["z"]] == [1.25, 2.0]
        assert all(p["description"] == p["name"] + "-" + sample.name for p in final["players"])
        assert all(m["text"] == "chat-" + sample.name for s in records for m in s["chat"])
        if stage == "vwcheck-restore":
            assert all(not s["chat"] for s in records)
        else:
            assert final["chat"]
    return start, end, sample.name, ports


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Use Python without -O.")
    args = [Path(arg).resolve(strict=True) for arg in sys.argv[1:]]
    with ThreadPoolExecutor(2) as pool:
        jobs = [pool.submit(run, *args) for _ in range(2)]
        a, b = [job.result() for job in jobs]
    overlap = min(a[1], b[1]) - max(a[0], b[0])
    assert overlap > 0 and a[2] != b[2]
    assert a[3][0] != b[3][0] and a[3][1] != b[3][1]
    print(f"PASS {overlap:.2f}s supervisor overlap, distinct profiles and ports, "
          "each chat contained only its own marker and cleared on restore")
