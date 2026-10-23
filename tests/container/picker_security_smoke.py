"""Run in a live picker with explicit immutable mounts; never write input trees."""

import os
import sys
import uuid
from pathlib import Path

expected_uid = int(sys.argv[1]) if len(sys.argv) > 1 else 10001
assert os.geteuid() == os.getegid() == expected_uid
assert not Path("/var/run/docker.sock").exists()
for directory in ("/app", "/results", "/genomes"):
    marker = Path(directory) / ("picker-write-probe-" + uuid.uuid4().hex)
    try:
        marker.write_text("write must be refused")
    except OSError:
        pass
    else:
        raise AssertionError("immutable mount/root writable: " + directory)
for directory in ("/scratch", "/selections"):
    marker = Path(directory) / (".picker-runtime-probe-" + uuid.uuid4().hex)
    marker.write_text(f"uid={os.geteuid()} gid={os.getegid()}\n")
    assert marker.stat().st_uid == expected_uid
print("picker security smoke: PASS")
