"""Validate rendered Compose security, storage, and host-binding contracts."""

from __future__ import annotations

import json
import sys


def main() -> int:
    if len(sys.argv) not in (3, 4):
        raise SystemExit(
            "usage: compose_contract.py EXPECTED_HOST_IP EXPECTED_MOUNT_KIND [EXPECTED_PORT]"
        )
    expected_host_ip, expected_mount_kind = sys.argv[1:3]
    expected_port = sys.argv[3] if len(sys.argv) == 4 else "8501"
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
            "published": expected_port,
            "protocol": "tcp",
            "host_ip": expected_host_ip,
        }
    ]
    mounts = {mount["target"]: mount for mount in app["volumes"]}
    assert set(mounts) == {"/scratch", "/genomes", "/results", "/selections"}
    assert {mount["type"] for mount in mounts.values()} == {expected_mount_kind}
    assert all(not mount.get("read_only", False) for mount in mounts.values())
    rendered = json.dumps(config)
    assert "/var/run/docker.sock" not in rendered
    assert "docker.sock" not in rendered
    assert app["environment"] == {
        "NICEGUI_STORAGE_PATH": "/scratch/nicegui-storage",
        "CRISPR_DRAWER_GENOMES": "/genomes",
        "CRISPR_DRAWER_HOMARM_TIMEOUT_SECONDS": "900",
        "CRISPR_DRAWER_MAX_DONOR_BASES": "20000000",
        "CRISPR_DRAWER_MAX_DONOR_INPUT_BYTES": "40000000",
        "CRISPR_DRAWER_MAX_DONOR_RECORDS": "1000",
        "CRISPR_DRAWER_MAX_GENOME_BASES": "50000000",
        "CRISPR_DRAWER_MAX_GENOME_RECORDS": "10000",
        "CRISPR_DRAWER_MAX_INPUT_BYTES": "100000000",
        "CRISPR_DRAWER_MAX_TARGET_BASES": "400000",
        "CRISPR_DRAWER_MAX_TARGET_INPUT_BYTES": "2000000",
        "CRISPR_DRAWER_MAX_TARGET_RECORD_BASES": "40000",
        "CRISPR_DRAWER_MAX_TARGET_RECORDS": "100",
        "CRISPR_DRAWER_NCBI_TIMEOUT_SECONDS": "900",
        "CRISPR_DRAWER_PRESERVE_PUBLICATION_METADATA": "true",
        "CRISPR_DRAWER_RESULTS": "/results",
        "CRISPR_DRAWER_SELECTIONS": "/selections",
        "CRISPR_DRAWER_SCRATCH": "/scratch",
    }
    tmpfs = set(app["tmpfs"])
    assert any(item.startswith("/tmp:") for item in tmpfs)
    assert any(item.startswith("/home/crispr:") for item in tmpfs)
    print(f"compose contract: PASS ({expected_host_ip}, {expected_mount_kind})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
