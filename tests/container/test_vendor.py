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
        path = Path(relative)
        assert path not in expected, f"Duplicate upstream path: {path}"
        expected[path] = digest

    local_metadata = {
        Path("UPSTREAM.md"),
        Path("UPSTREAM_FILES.sha256"),
        Path("chopchop.runtime.py"),
    }
    actual = {path.relative_to(root) for path in root.rglob("*") if path.is_file()}
    for excluded in (
        "models/inDelphi-model",
        "svm_light",
        "uCRISPR",
        "CRISPRoff",
        "primer3_core",
        "twoBitToFa",
        "mountain.pl",
    ):
        assert not (root / excluded).exists(), f"Excluded upstream path: {excluded}"
    local_metadata.update(path for path in actual if path.parts[0] == "LOCAL_PATCHES")
    assert actual - local_metadata == set(expected)
    assert not any(path.name == ".git" for path in root.rglob("*"))

    for relative, digest in expected.items():
        assert hashlib.sha256((root / relative).read_bytes()).hexdigest() == digest

    runtime = root / "chopchop.runtime.py"
    assert hashlib.sha256(runtime.read_bytes()).hexdigest() == (
        "468951ab35ae5734f759d2b96cec9991a8925da1fa066dafe72a1c37ba330706"
    )


def test_required_upstream_programs_remain_executable() -> None:
    root = Path(os.environ["CHOPCHOP_HOME"])
    for relative in ("chopchop.py",):
        mode = (root / relative).stat().st_mode
        assert mode & stat.S_IXUSR
