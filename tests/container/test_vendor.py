import hashlib
import os
import stat
from pathlib import Path


def test_vendored_upstream_file_set_and_hashes() -> None:
    root = Path(os.environ["CHOPCHOP_HOME"])
    manifest = root / "UPSTREAM_FILES.sha256"
    expected: dict[Path, str] = {}
    for line in manifest.read_text().splitlines():
        digest, relative = line.split("  ", 1)
        expected[Path(relative)] = digest

    local_metadata = {
        Path("UPSTREAM.md"),
        Path("UPSTREAM_FILES.sha256"),
        Path("chopchop.runtime.py"),
    }
    actual = {path.relative_to(root) for path in root.rglob("*") if path.is_file()}
    local_metadata.update(path for path in actual if path.parts[0] == "LOCAL_PATCHES")
    assert actual - local_metadata == set(expected)
    assert not any(path.name == ".git" for path in root.rglob("*"))

    for relative, digest in expected.items():
        assert hashlib.sha256((root / relative).read_bytes()).hexdigest() == digest

    runtime = root / "chopchop.runtime.py"
    assert hashlib.sha256(runtime.read_bytes()).hexdigest() == (
        "48e2f161a63220000645c5f437444cb28c4fe1f0f2b162f39007c41c01d644b9"
    )


def test_required_upstream_programs_remain_executable() -> None:
    root = Path(os.environ["CHOPCHOP_HOME"])
    for relative in ("chopchop.py",):
        mode = (root / relative).stat().st_mode
        assert mode & stat.S_IXUSR
