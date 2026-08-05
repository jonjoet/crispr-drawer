"""Genome-index preparation with the pinned vendored Bowtie 1 binary."""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from crispr_drawer.errors import ToolExecutionError

BOWTIE_SMALL_INDEX_SUFFIXES = (
    ".1.ebwt",
    ".2.ebwt",
    ".3.ebwt",
    ".4.ebwt",
    ".rev.1.ebwt",
    ".rev.2.ebwt",
)


class IndexBuilder(Protocol):
    def version(self) -> str: ...

    def build(
        self, reference: Path, prefix: Path, stdout_path: Path, stderr_path: Path
    ) -> tuple[Path, ...]: ...


@dataclass(frozen=True, slots=True)
class BowtieIndexBuilder:
    chopchop_home: Path
    timeout_seconds: int = 900

    @property
    def executable(self) -> Path:
        return self.chopchop_home / "bowtie" / "bowtie-build-s"

    def version(self) -> str:
        executable = self._validated_executable()
        try:
            completed = subprocess.run(
                [str(executable), "--version"],
                check=False,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                timeout=30,
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            raise ToolExecutionError(
                f"cannot execute pinned Bowtie builder: {executable}"
            ) from error
        output = completed.stdout.decode("utf-8", errors="replace").strip()
        if completed.returncode != 0 or not output:
            raise ToolExecutionError("pinned Bowtie builder did not report a version")
        first_line = output.splitlines()[0]
        return first_line.replace(str(executable), executable.name, 1)

    def build(
        self, reference: Path, prefix: Path, stdout_path: Path, stderr_path: Path
    ) -> tuple[Path, ...]:
        executable = self._validated_executable()
        prefix.parent.mkdir(parents=True, exist_ok=True)
        stdout_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with stdout_path.open("wb") as stdout_handle, stderr_path.open("wb") as stderr_handle:
                completed = subprocess.run(
                    [str(executable), str(reference), str(prefix)],
                    check=False,
                    stdin=subprocess.DEVNULL,
                    stdout=stdout_handle,
                    stderr=stderr_handle,
                    timeout=self.timeout_seconds,
                )
        except (OSError, subprocess.TimeoutExpired) as error:
            raise ToolExecutionError("Bowtie index build could not complete") from error
        if completed.returncode != 0:
            raise ToolExecutionError(
                "Bowtie index build failed with exit code "
                f"{completed.returncode}; see retained logs"
            )
        outputs = tuple(Path(str(prefix) + suffix) for suffix in BOWTIE_SMALL_INDEX_SUFFIXES)
        missing = [path.name for path in outputs if not path.is_file() or path.stat().st_size == 0]
        if missing:
            raise ToolExecutionError(f"Bowtie index build omitted required artifacts: {missing}")
        return outputs

    def _validated_executable(self) -> Path:
        executable = self.executable
        if executable.is_symlink() or not executable.is_file():
            raise ToolExecutionError(f"pinned Bowtie builder is missing: {executable}")
        return executable
