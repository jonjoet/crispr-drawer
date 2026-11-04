"""Unified command-line entry point."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

from crispr_drawer import __version__
from crispr_drawer.config import ConfigurationError, StorageConfig
from crispr_drawer.constructs import assemble_constructs, read_scaffold
from crispr_drawer.errors import CrisprDrawerError, InputValidationError
from crispr_drawer.genomes import GenomeRegistry
from crispr_drawer.guide_exports import GuideWorkflow
from crispr_drawer.guides import PROFILES, GuideParameters
from crispr_drawer.homarm import HomarmWorkflow
from crispr_drawer.selection_exports import (
    export_selection,
    import_selection_table,
    selection_table,
)
from crispr_drawer.selections import GuideSelection, SelectionStore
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

    selection = guides_commands.add_parser(
        "selection", help="save and export manual guide selections"
    )
    selections = selection.add_subparsers(dest="selection_command", metavar="COMMAND")
    save = selections.add_parser("save", help="create a named selection, including an empty set")
    save.add_argument("--result-id", required=True)
    save.add_argument("--name", required=True)
    save.add_argument("--max-guides-per-target", required=True, type=int)
    save.add_argument("--guide-id", action="append", default=[])
    save.set_defaults(handler=_selection_save)
    inspect_selection = selections.add_parser("inspect", help="validate and reopen a selection")
    inspect_selection.add_argument("selection_id")
    inspect_selection.set_defaults(handler=_selection_inspect)
    export = selections.add_parser("export", help="export selected guides in source order")
    export.add_argument("selection_id")
    export.add_argument("--layout", choices=("original", "long", "wide"), required=True)
    export.add_argument("--output-dir", required=True, type=Path)
    export.set_defaults(handler=_selection_export)
    assemble = guides_commands.add_parser(
        "assemble", help="assemble spacers into named FASTA scaffolds"
    )
    source = assemble.add_mutually_exclusive_group(required=True)
    source.add_argument("--selection-id")
    source.add_argument("--selection-table", type=Path)
    assemble.add_argument("--scaffold", action="append", required=True, metavar="NAME=FILE")
    assemble.add_argument("--leading-slot", action="append", default=[], metavar="NAME")
    assemble.add_argument("--trailing-slot", action="append", default=[], metavar="NAME")
    assemble.add_argument("--output-dir", required=True, type=Path)
    assemble.add_argument("--restriction-enzyme", action="append", default=[], metavar="NAME",
                          help="screen spacers and complete constructs; repeat for each enzyme")
    assemble.set_defaults(handler=_guides_assemble)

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


def _selection_storage() -> StorageConfig:
    try:
        return StorageConfig.from_environment()
    except ConfigurationError as error:
        raise InputValidationError(str(error)) from error


def _selection_save(args: argparse.Namespace) -> int:
    store = SelectionStore(_selection_storage())
    result = store.result(args.result_id)
    selection = GuideSelection.create(result, args.name, args.max_guides_per_target,
                                      tuple(args.guide_id))
    loaded = store.save(selection)
    sys.stdout.buffer.write(canonical_json_bytes(loaded.selection.to_json()))
    return 0


def _selection_inspect(args: argparse.Namespace) -> int:
    loaded = SelectionStore(_selection_storage()).load(args.selection_id)
    sys.stdout.buffer.write(canonical_json_bytes(loaded.selection.to_json()))
    return 0


def _selection_export(args: argparse.Namespace) -> int:
    storage = _selection_storage()
    loaded = SelectionStore(storage).load(args.selection_id)
    path = export_selection(loaded, args.layout, args.output_dir, storage)
    sys.stdout.buffer.write(canonical_json_bytes({"export_directory": str(path)}))
    return 0


def _guides_assemble(args: argparse.Namespace) -> int:
    storage = _selection_storage()
    table = (selection_table(SelectionStore(storage).load(args.selection_id))
             if args.selection_id else import_selection_table(args.selection_table))
    paths: dict[str, Path] = {}
    for value in args.scaffold:
        name, separator, filename = value.partition("=")
        if not separator or not filename or name in paths:
            raise InputValidationError("scaffolds must have unique NAME=FILE assignments")
        paths[name] = Path(filename)
    leading, trailing = set(args.leading_slot), set(args.trailing_slot)
    if (leading | trailing) - paths.keys():
        raise InputValidationError("end-slot option refers to an unknown scaffold name")
    scaffolds = tuple(read_scaffold(path, name, leading_slot=name in leading,
                                   trailing_slot=name in trailing) for name, path in paths.items())
    path = assemble_constructs(table, scaffolds, args.output_dir, storage,
                              restriction_enzymes=tuple(args.restriction_enzyme))
    sys.stdout.buffer.write(canonical_json_bytes({"export_directory": str(path)}))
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
