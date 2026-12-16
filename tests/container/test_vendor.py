import hashlib
import os
import stat
from pathlib import Path

BOWTIE_PROGRAMS = {
    Path("bowtie/bowtie"),
    Path("bowtie/bowtie-align-l"),
    Path("bowtie/bowtie-align-s"),
    Path("bowtie/bowtie-build"),
    Path("bowtie/bowtie-build-l"),
    Path("bowtie/bowtie-build-s"),
}
DEEPCPF1_WEIGHTS = Path("models/Seq_deepCpf1_weights.h5")


def _read_manifest(manifest: Path) -> dict[Path, str]:
    expected: dict[Path, str] = {}
    for line in manifest.read_text().splitlines():
        digest, relative = line.split("  ", 1)
        path = Path(relative)
        assert path not in expected, f"Duplicate upstream path: {path}"
        expected[path] = digest
    return expected


def test_vendored_upstream_file_set_and_hashes() -> None:
    root = Path(os.environ["CHOPCHOP_HOME"])
    vendored = _read_manifest(root / "UPSTREAM_FILES.sha256")
    downloaded = _read_manifest(root / "BOWTIE_FILES.sha256")
    assert downloaded.keys() == BOWTIE_PROGRAMS
    weights = _read_manifest(root / "DEEPCPF1_FILES.sha256")
    assert weights.keys() == {DEEPCPF1_WEIGHTS}
    assert DEEPCPF1_WEIGHTS not in vendored
    assert {p for p in vendored if p.parts[0] == "bowtie"} == {Path("bowtie/LICENSE")}
    expected = vendored | downloaded | weights

    local_files = {
        Path("UPSTREAM.md"),
        Path("UPSTREAM_FILES.sha256"),
        Path("BOWTIE_FILES.sha256"),
        Path("DEEPCPF1_FILES.sha256"),
        Path("LOCAL_PATCHES/0001-scoring.patch"),
        Path("LOCAL_PATCHES/apply.py"),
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
    assert local_files.isdisjoint(expected)
    assert actual == set(expected) | local_files
    assert not any(path.name == ".git" for path in root.rglob("*"))

    for relative, digest in expected.items():
        assert hashlib.sha256((root / relative).read_bytes()).hexdigest() == digest


def test_generated_runtime_hash() -> None:
    runtime = Path(os.environ["CHOPCHOP_HOME"]) / "chopchop.runtime.py"
    assert hashlib.sha256(runtime.read_bytes()).hexdigest() == (
        "468951ab35ae5734f759d2b96cec9991a8925da1fa066dafe72a1c37ba330706"
    )


def test_required_upstream_programs_remain_executable() -> None:
    root = Path(os.environ["CHOPCHOP_HOME"])
    for relative in {Path("chopchop.py"), *BOWTIE_PROGRAMS}:
        mode = (root / relative).stat().st_mode
        assert mode & stat.S_IXUSR
