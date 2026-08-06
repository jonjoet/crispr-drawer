"""Browser-test harness for the production Streamlit renderers with local fake tools."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import streamlit as st

from crispr_drawer.config import StorageConfig
from crispr_drawer.fasta import GenomeLimits
from crispr_drawer.files import sha256_file
from crispr_drawer.genomes import (
    RegistryIssue,
    VerifiedGuideArtifact,
    VerifiedGuideGenome,
    VerifiedHomarmGenome,
)
from crispr_drawer.guide_exports import GuideWorkflow
from crispr_drawer.guides import (
    CommandExecution,
    GuideDesigner,
    GuideLimits,
)
from crispr_drawer.homarm import (
    MINIMAP2_VERSION,
    AlignmentExecution,
    HomarmPolicy,
    HomarmWorkflow,
)
from crispr_drawer.models import SequenceRecord
from crispr_drawer.ui import app_title
from streamlit_app.ui_pages import (
    render_genomes,
    render_guides,
    render_homarm,
    render_results,
)


@dataclass(frozen=True)
class FixtureManifest:
    genome_id: str
    display_name: str
    guide_design_available: bool
    homarm_available: bool
    sequences: tuple[SequenceRecord, ...]

    def to_json(self) -> dict[str, object]:
        return {
            "capabilities": {
                "guide_design": self.guide_design_available,
                "homarm": self.homarm_available,
            },
            "display_name": self.display_name,
            "genome_id": self.genome_id,
            "state": "ready",
        }


@dataclass
class FixtureRunner:
    calls: list[tuple[str, ...]] = field(default_factory=list)

    def run(
        self,
        argv: Sequence[str],
        *,
        cwd: Path,
        environment: Mapping[str, str],
        stdout_path: Path,
        stderr_path: Path,
        timeout_seconds: int,
    ) -> CommandExecution:
        del cwd, environment, timeout_seconds
        self.calls.append(tuple(argv))
        target_path = Path(argv[argv.index("-Target") + 1])
        target_id = target_path.read_text(encoding="utf-8").splitlines()[0][1:].split()[0]
        stdout_path.write_text(
            "Rank\tTarget sequence\tGenomic location\tStrand\tGC content (%)\t"
            "Self-complementarity\tEfficiency\tMM0\tMM1\tMM2\tMM3\n"
            f"1\tTTTACCCCCCCCCCCCCCCCCCCCC\t{target_id}:5\t+\t47\t0\t12.50\t0\t1\t2\t3\n",
            encoding="utf-8",
        )
        stderr_path.write_text("fixture candidate warning\n", encoding="utf-8")
        return CommandExecution(0, 0.1, 0.01, 0.01, 512)


@dataclass
class FixtureAligner:
    def version(self) -> str:
        return MINIMAP2_VERSION

    def align(
        self,
        reference: Path,
        donors: Path,
        sam_path: Path,
        stderr_path: Path,
        policy: HomarmPolicy,
    ) -> AlignmentExecution:
        del reference, donors, policy
        sam_path.write_text(
            "@HD\tVN:1.6\tSO:unknown\n"
            "@SQ\tSN:chr\tLN:50000\n"
            + "\n".join(
                (
                    _sam_row(0, 101, "100M900S", 100),
                    _sam_row(2048, 201, "900S100M", 100),
                    _sam_row(256, 20_001, "400M600S", 400),
                    _sam_row(2304, 20_401, "600S400M", 400),
                )
            )
            + "\n",
            encoding="utf-8",
        )
        stderr_path.write_text("fixture minimap2 evidence\n", encoding="utf-8")
        return AlignmentExecution(("minimap2", "fixture"), 0, 0.1)


class FixtureRegistry:
    def __init__(
        self,
        storage: StorageConfig,
        guide_genome: VerifiedGuideGenome,
        homarm_genome: VerifiedHomarmGenome,
        manifest: FixtureManifest,
    ) -> None:
        self.storage = storage
        self.limits = GenomeLimits(10, 100_000, 1_000_000)
        self.guide_genome = guide_genome
        self.homarm_genome = homarm_genome
        self.manifest = manifest

    def scan_ready(self) -> tuple[tuple[FixtureManifest, ...], tuple[RegistryIssue, ...]]:
        return (self.manifest,), (RegistryIssue("broken-entry", "manifest state is not ready"),)

    def inspect(self, genome_id: str) -> FixtureManifest:
        assert genome_id == self.manifest.genome_id
        return self.manifest

    def resolve_for_guide_design(self, genome_id: str) -> VerifiedGuideGenome:
        assert genome_id == self.manifest.genome_id
        return self.guide_genome

    def resolve_for_homarm(self, genome_id: str) -> VerifiedHomarmGenome:
        assert genome_id == self.manifest.genome_id
        return self.homarm_genome


@st.cache_resource
def fixture_services() -> tuple[FixtureRegistry, GuideWorkflow, HomarmWorkflow, Path]:
    storage = StorageConfig.from_environment()
    fixture = storage.scratch / "browser-fixture"
    chopchop = fixture / "chopchop"
    (chopchop / "bowtie").mkdir(parents=True, exist_ok=True)
    (chopchop / "chopchop.runtime.py").write_text("fixture\n", encoding="utf-8")
    (chopchop / "bowtie" / "bowtie").write_text("fixture\n", encoding="utf-8")
    python = fixture / "python2.7"
    python.write_text("fixture\n", encoding="utf-8")

    index_directory = storage.genomes / "ready-alpha" / "indexes" / "bowtie"
    index_directory.mkdir(parents=True, exist_ok=True)
    guide_artifacts = []
    for suffix in (".1.ebwt", ".2.ebwt", ".3.ebwt", ".4.ebwt", ".rev.1.ebwt", ".rev.2.ebwt"):
        path = index_directory / ("ready-alpha" + suffix)
        path.write_text(suffix, encoding="utf-8")
        guide_artifacts.append(
            VerifiedGuideArtifact(path, path.stat().st_size, sha256_file(path))
        )
    guide_genome = VerifiedGuideGenome(
        "ready-alpha",
        index_directory,
        "ready-alpha",
        "a" * 64,
        tuple(guide_artifacts),
    )

    reference_root = storage.genomes / "ready-alpha" / "reference"
    reference_root.mkdir(parents=True, exist_ok=True)
    fasta = reference_root / "reference.fasta"
    fai = reference_root / "reference.fasta.fai"
    fasta.write_text(">chr\n" + "A" * 50_000 + "\n", encoding="utf-8")
    fai.write_text("chr\t50000\t5\t50000\t50001\n", encoding="utf-8")
    reference_artifacts = tuple(
        VerifiedGuideArtifact(path, path.stat().st_size, sha256_file(path))
        for path in (fasta, fai)
    )
    sequence = SequenceRecord("chr", "", 50_000, "b" * 64)
    homarm_genome = VerifiedHomarmGenome(
        "ready-alpha", fasta, fai, "a" * 64, (sequence,), reference_artifacts
    )
    manifest = FixtureManifest("ready-alpha", "Ready Alpha", True, True, (sequence,))
    registry = FixtureRegistry(storage, guide_genome, homarm_genome, manifest)
    guide_workflow = GuideWorkflow(
        GuideDesigner(
            storage.scratch,
            chopchop,
            python,
            GuideLimits(10, 10_000, 100_000, 2_000),
            FixtureRunner(),
            30,
        ),
        storage.results,
    )
    homarm_workflow = HomarmWorkflow(
        storage.scratch,
        storage.results,
        FixtureAligner(),
    )
    return registry, guide_workflow, homarm_workflow, storage.results


def _sam_row(flag: int, position: int, cigar: str, score: int) -> str:
    return (
        f"donor-design\t{flag}\tchr\t{position}\t60\t{cigar}\t*\t0\t0\t*\t*"
        f"\tNM:i:0\tAS:i:{score}"
    )


st.set_page_config(page_title=f"Browser fixture · {app_title()}", page_icon="🧬", layout="wide")
registry, guide_workflow, homarm_workflow, results_root = fixture_services()
page = st.sidebar.radio(
    "Fixture page",
    ("Genomes", "Guide design", "Homarm", "Completed results"),
)
if page == "Genomes":
    render_genomes(registry)
elif page == "Guide design":
    render_guides(registry, guide_workflow)
elif page == "Homarm":
    render_homarm(registry, homarm_workflow)
else:
    render_results(results_root)
