"""Run inside the production container with its declared read-only/mount policy."""

from __future__ import annotations

import os
from pathlib import Path


def main() -> int:
    assert os.geteuid() == 10001
    assert os.getegid() == 10001
    assert not Path("/var/run/docker.sock").exists()
    try:
        Path("/app/rootfs-write-must-fail").write_text("unsafe\n", encoding="utf-8")
    except OSError:
        pass
    else:
        raise AssertionError("production root filesystem is writable")
    for root in (Path("/scratch"), Path("/genomes"), Path("/results"), Path("/selections")):
        marker = root / "security-smoke-writable"
        marker.write_text(f"uid={os.geteuid()} gid={os.getegid()}\n", encoding="utf-8")
        assert marker.read_text(encoding="utf-8").startswith("uid=10001")
    print("container security smoke: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
