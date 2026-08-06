"""Validate rendered Compose security, storage, and host-binding contracts."""

from __future__ import annotations

import json
import sys


def main() -> int:
    if len(sys.argv) != 3:
        raise SystemExit("usage: compose_contract.py EXPECTED_HOST_IP EXPECTED_MOUNT_KIND")
    expected_host_ip, expected_mount_kind = sys.argv[1:]
    config = json.load(sys.stdin)
    services = config["services"]
    assert tuple(services) == ("app",), services
    app = services["app"]
    assert str(app["user"]) == "10001:10001"
    assert app["read_only"] is True
    assert app["security_opt"] == ["no-new-privileges:true"]
    assert app["cap_drop"] == ["ALL"]
    assert app["ports"] == [
        {
            "mode": "ingress",
            "target": 8501,
            "published": "8501",
            "protocol": "tcp",
            "host_ip": expected_host_ip,
        }
    ]
    mounts = {mount["target"]: mount for mount in app["volumes"]}
    assert set(mounts) == {"/scratch", "/genomes", "/results"}
    assert {mount["type"] for mount in mounts.values()} == {expected_mount_kind}
    assert all(not mount.get("read_only", False) for mount in mounts.values())
    rendered = json.dumps(config)
    assert "/var/run/docker.sock" not in rendered
    assert "docker.sock" not in rendered
    assert app["environment"] == {
        "CRISPR_DRAWER_GENOMES": "/genomes",
        "CRISPR_DRAWER_RESULTS": "/results",
        "CRISPR_DRAWER_SCRATCH": "/scratch",
    }
    tmpfs = set(app["tmpfs"])
    assert any(item.startswith("/tmp:") for item in tmpfs)
    assert any(item.startswith("/home/crispr:") for item in tmpfs)
    print(f"compose contract: PASS ({expected_host_ip}, {expected_mount_kind})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
