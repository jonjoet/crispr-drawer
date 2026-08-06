"""Unified command-line entry point."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

from crispr_drawer import __version__
from crispr_drawer.errors import CrisprDrawerError
from crispr_drawer.genomes import GenomeRegistry
from crispr_drawer.guide_exports import GuideWorkflow
from crispr_drawer.guides import PROFILES, GuideParameters
from crispr_drawer.homarm import HomarmWorkflow
from crispr_drawer.serialization import JsonValue, TsvScalar, canonical_json_bytes, stable_tsv_bytes

Handler = Callable[[argparse.Namespace], int]

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="crispr-drawer",
        description="Genome onboarding, CHOPCHOP guide design, and complete-donor Homarm",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    domains = parser.add_subparsers(dest="domain", metavar="DOMAIN")

    genome = domains.add_parser("genome", help="manage the immutable genome registry")
    genome_commands = genome.add_subparsers(dest="command", metavar="COMMAND")
    add = genome_commands.add_parser(
        "add", help="validate, prepare, and publish an uploaded genome"
    )
    add.add_argument("--genome-id", required=True)
    add.add_argument("--display-name", required=True)
    add.add_argument("--fasta", required=True, type=Path)
    add.add_argument("--gff3", type=Path)
    add.set_defaults(handler=_genome_add)

    fetch = genome_commands.add_parser(
        "fetch", help="fetch, prepare, and publish one versioned NCBI assembly accession"
    )
    fetch.add_argument("accession")
    fetch.add_argument("--genome-id")
    fetch.add_argument("--display-name")
    fetch.set_defaults(handler=_genome_fetch)

    list_command = genome_commands.add_parser("list", help="list structurally valid ready genomes")
    list_command.add_argument("--json", action="store_true", dest="as_json")
    list_command.set_defaults(handler=_genome_list)

    inspect = genome_commands.add_parser("inspect", help="validate and print one ready manifest")
    inspect.add_argument("genome_id")
    inspect.set_defaults(handler=_genome_inspect)

    cleanup = genome_commands.add_parser(
        "cleanup-staging", help="remove orphan staging from genome and result volumes"
    )
    cleanup.set_defaults(handler=_cleanup_staging)

    guides = domains.add_parser("guides", help="design guides with the pinned CHOPCHOP engine")
    guides_commands = guides.add_subparsers(dest="command", metavar="COMMAND")
    design = guides_commands.add_parser(
        "design", help="run pinned CHOPCHOP sequentially for target FASTA records"
    )
    design.add_argument("--targets", required=True, type=Path)
    design.add_argument("--annotation", type=Path)
    design.add_argument("--genome-id", required=True)
    design.add_argument("--output-name")
    design.add_argument("--enzyme", required=True, choices=tuple(PROFILES))
    design.add_argument("--pam")
    design.add_argument("--guide-length", type=int)
    design.add_argument("--max-mismatches", type=int)
    design.add_argument("--scoring-method", choices=("KIM_2018", "DOENCH_2016"))
    design.set_defaults(handler=_guides_design)

    homarm = domains.add_parser("homarm", help="check complete donor terminal placements")
    homarm_commands = homarm.add_subparsers(dest="command", metavar="COMMAND")
    check = homarm_commands.add_parser(
        "check", help="align complete donor records and classify terminal placements"
    )
    check.add_argument("--donors", required=True, type=Path)
    check.add_argument("--genome-id", required=True)
    check.add_argument("--output-name")
    check.set_defaults(handler=_homarm_check)
    return parser


def _genome_add(args: argparse.Namespace) -> int:
    registry = GenomeRegistry.from_environment()
    published = registry.add_upload(
        genome_id=str(args.genome_id),
        display_name=str(args.display_name),
        fasta_path=args.fasta,
        gff3_path=args.gff3,
    )
    manifest = registry.inspect(published.name)
    sys.stdout.buffer.write(canonical_json_bytes(manifest.to_json()))
    return 0


def _genome_fetch(args: argparse.Namespace) -> int:
    registry = GenomeRegistry.from_environment()
    published = registry.add_accession(
        accession=str(args.accession),
        genome_id=str(args.genome_id) if args.genome_id is not None else None,
        display_name=str(args.display_name) if args.display_name is not None else None,
    )
    manifest = registry.inspect(published.name)
    sys.stdout.buffer.write(canonical_json_bytes(manifest.to_json()))
    return 0


def _genome_list(args: argparse.Namespace) -> int:
    manifests, issues = GenomeRegistry.from_environment().scan_ready()
    if args.as_json:
        value: JsonValue = [
            {
                "display_name": manifest.display_name,
                "genome_id": manifest.genome_id,
                "sequence_count": len(manifest.sequences),
                "total_bases": sum(sequence.length for sequence in manifest.sequences),
            }
            for manifest in manifests
        ]
        sys.stdout.buffer.write(canonical_json_bytes(value))
    else:
        rows: list[dict[str, TsvScalar]] = [
            {
                "genome_id": manifest.genome_id,
                "display_name": manifest.display_name,
                "sequence_count": len(manifest.sequences),
                "total_bases": sum(sequence.length for sequence in manifest.sequences),
            }
            for manifest in manifests
        ]
        sys.stdout.buffer.write(
            stable_tsv_bytes(("genome_id", "display_name", "sequence_count", "total_bases"), rows)
        )
    for issue in issues:
        print(
            f"warning: skipped registry entry {issue.entry_name!r}: {issue.message}",
            file=sys.stderr,
        )
    return 0


def _genome_inspect(args: argparse.Namespace) -> int:
    manifest = GenomeRegistry.from_environment().inspect(str(args.genome_id))
    sys.stdout.buffer.write(canonical_json_bytes(manifest.to_json()))
    return 0


def _cleanup_staging(args: argparse.Namespace) -> int:
    del args
    removed = GenomeRegistry.from_environment().cleanup_staging()
    value: JsonValue = {key: list(names) for key, names in removed.items()}
    sys.stdout.buffer.write(canonical_json_bytes(value))
    return 0


def _guides_design(args: argparse.Namespace) -> int:
    defaults = GuideParameters.defaults(str(args.enzyme))
    parameters = GuideParameters(
        profile=defaults.profile,
        pam=str(args.pam) if args.pam is not None else defaults.pam,
        guide_length=(
            int(args.guide_length) if args.guide_length is not None else defaults.guide_length
        ),
        max_mismatches=(
            int(args.max_mismatches)
            if args.max_mismatches is not None
            else defaults.max_mismatches
        ),
        scoring_method=(
            str(args.scoring_method)
            if args.scoring_method is not None
            else defaults.scoring_method
        ),
    )
    genome = GenomeRegistry.from_environment().resolve_for_guide_design(str(args.genome_id))
    run = GuideWorkflow.from_environment().run(
        args.targets,
        genome,
        parameters,
        annotation_path=args.annotation,
        result_id=str(args.output_name) if args.output_name is not None else None,
    )
    value: JsonValue = {
        "archive": str(run.archive),
        "combined_table": str(run.combined_table),
        "metadata": str(run.metadata),
        "result_id": run.result_id,
        "succeeded": sum(target.status == "succeeded" for target in run.targets),
        "failed": sum(target.status == "failed" for target in run.targets),
        "result_directory": str(run.directory),
    }
    sys.stdout.buffer.write(canonical_json_bytes(value))
    return 0


def _homarm_check(args: argparse.Namespace) -> int:
    genome = GenomeRegistry.from_environment().resolve_for_homarm(str(args.genome_id))
    run = HomarmWorkflow.from_environment().run(
        args.donors,
        genome,
        result_id=str(args.output_name) if args.output_name is not None else None,
    )
    value: JsonValue = {
        "archive": str(run.archive),
        "compatible": sum(status.compatible_count > 0 for status in run.evidence.statuses),
        "metadata": str(run.metadata),
        "pairs_table": str(run.pairs_table),
        "result_directory": str(run.directory),
        "result_id": run.result_id,
        "total_donors": len(run.evidence.statuses),
    }
    sys.stdout.buffer.write(canonical_json_bytes(value))
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    handler: Handler | None = getattr(args, "handler", None)
    if handler is None:
        parser.print_help()
        return 0
    try:
        return handler(args)
    except CrisprDrawerError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
