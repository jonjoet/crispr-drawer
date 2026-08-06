"""Thin Streamlit renderers that call the shared library surfaces directly."""

from __future__ import annotations

from dataclasses import asdict
from pathlib import Path

import streamlit as st

from crispr_drawer.config import StorageConfig
from crispr_drawer.errors import CrisprDrawerError
from crispr_drawer.genomes import GenomeRegistry
from crispr_drawer.guide_exports import GuideWorkflow
from crispr_drawer.guides import PROFILES, GuideParameters
from crispr_drawer.homarm import HomarmWorkflow
from crispr_drawer.ui import (
    apply_selected_profile_defaults,
    discard_upload,
    initialize_guide_form_state,
    read_tsv_rows,
    refresh_upload_snapshot,
    scan_completed_results,
    sync_derived_output_name,
)


def render_genomes(registry: GenomeRegistry | None = None) -> None:
    registry = registry or GenomeRegistry.from_environment()
    st.title("Genome onboarding and inspection")
    st.caption(
        "Only checksum-bound, immutable ready genomes are selectable by guide design and Homarm."
    )
    manifests, issues = registry.scan_ready()
    _show_registry_issues(issues)
    if manifests:
        st.dataframe(
            [
                {
                    "Genome ID": manifest.genome_id,
                    "Display name": manifest.display_name,
                    "Sequences": len(manifest.sequences),
                    "Total bases": sum(sequence.length for sequence in manifest.sequences),
                    "Guide design": manifest.guide_design_available,
                    "Homarm": manifest.homarm_available,
                }
                for manifest in manifests
            ],
            hide_index=True,
            use_container_width=True,
        )
    else:
        st.info("No ready genomes are registered yet.")

    upload_tab, accession_tab, inspect_tab = st.tabs(
        ("Upload genome", "Fetch accession", "Inspect ready genome")
    )
    with upload_tab:
        st.write("Upload FASTA and optional plain GFF3. GenBank is not supported.")
        fasta = st.file_uploader(
            "Genome FASTA", type=("fa", "fasta", "fna", "fas", "gb", "gbk"), key="genome_fasta"
        )
        annotation = st.file_uploader(
            "Optional genome GFF3", type=("gff", "gff3"), key="genome_gff3"
        )
        fasta_snapshot = _immediate_upload(
            fasta,
            "genome_fasta_snapshot",
            registry.storage.scratch,
            registry.limits.max_input_bytes,
        )
        annotation_snapshot = _immediate_upload(
            annotation,
            "genome_gff3_snapshot",
            registry.storage.scratch,
            registry.limits.max_input_bytes,
        )
        genome_id = st.text_input("Genome ID", key="genome_upload_id")
        display_name = st.text_input("Display name", key="genome_upload_display")
        if st.button("Prepare and publish uploaded genome", type="primary"):
            if fasta_snapshot is None:
                st.error("Choose a genome FASTA first.")
            else:
                try:
                    with st.status("Preparing genome in disposable scratch…", expanded=True) as box:
                        box.write("Validating and normalizing uploaded files")
                        published = registry.add_upload(
                            genome_id,
                            display_name,
                            fasta_snapshot.path,
                            annotation_snapshot.path if annotation_snapshot is not None else None,
                        )
                        box.write("Verifying indexes and publishing immutable ready genome")
                        box.update(label="Genome is ready", state="complete")
                    st.success(f"Published ready genome `{published.name}`.")
                except (CrisprDrawerError, OSError, ValueError) as error:
                    st.error(str(error))
                finally:
                    _release_upload("genome_fasta_snapshot")
                    _release_upload("genome_gff3_snapshot")

    with accession_tab:
        st.write("Fetch one exact versioned NCBI `GCF_` or `GCA_` assembly accession.")
        accession = st.text_input("Versioned assembly accession", key="genome_accession")
        fetched_id = st.text_input("Genome ID override (optional)", key="genome_fetch_id")
        fetched_name = st.text_input("Display name override (optional)", key="genome_fetch_name")
        if st.button("Fetch, prepare, and publish accession", type="primary"):
            try:
                with st.status("Fetching into disposable scratch…", expanded=True) as box:
                    box.write("Downloading and validating the pinned NCBI package")
                    published = registry.add_accession(
                        accession,
                        genome_id=fetched_id or None,
                        display_name=fetched_name or None,
                    )
                    box.write("Preparing indexes and publishing immutable ready genome")
                    box.update(label="Genome is ready", state="complete")
                st.success(f"Published ready genome `{published.name}`.")
            except (CrisprDrawerError, OSError, ValueError) as error:
                st.error(str(error))

    with inspect_tab:
        selected = _genome_selectbox(manifests, "Ready genome", "genome_inspect", None)
        if selected is not None:
            try:
                st.json(registry.inspect(selected).to_json(), expanded=False)
            except (CrisprDrawerError, OSError, ValueError) as error:
                st.error(str(error))


def render_guides(
    registry: GenomeRegistry | None = None,
    workflow: GuideWorkflow | None = None,
) -> None:
    registry = registry or GenomeRegistry.from_environment()
    workflow = workflow or GuideWorkflow.from_environment()
    initialize_guide_form_state(st.session_state)
    st.title("Guide design")
    st.caption("Each FASTA record runs sequentially; successful siblings survive target failures.")
    manifests, issues = registry.scan_ready()
    _show_registry_issues(issues)
    eligible = tuple(manifest for manifest in manifests if manifest.guide_design_available)
    selected = _genome_selectbox(eligible, "Ready guide-design genome", "guide_genome", None)

    targets = st.file_uploader(
        "Target FASTA", type=("fa", "fasta", "fna", "fas"), key="guide_targets"
    )
    annotation = st.file_uploader(
        "Optional target GFF3", type=("gff", "gff3"), key="guide_annotation"
    )
    targets_snapshot = _immediate_upload(
        targets,
        "guide_targets_snapshot",
        workflow.designer.scratch_root,
        workflow.designer.limits.max_input_bytes,
    )
    annotation_snapshot = _immediate_upload(
        annotation,
        "guide_annotation_snapshot",
        workflow.designer.scratch_root,
        workflow.designer.limits.max_input_bytes,
    )
    sync_derived_output_name(
        st.session_state,
        targets.name if targets is not None else None,
        workflow="guides",
        value_key="guide_output_name",
        source_key="guide_output_source",
    )

    st.selectbox(
        "Enzyme",
        options=tuple(PROFILES),
        format_func=lambda key: PROFILES[key].label,
        key="guide_profile",
        on_change=apply_selected_profile_defaults,
        args=(st.session_state,),
    )
    if st.button("Reset selected enzyme defaults"):
        apply_selected_profile_defaults(st.session_state)
        st.rerun()
    left, middle, right = st.columns(3)
    left.text_input("PAM", key="guide_pam")
    middle.number_input("Guide length", min_value=1, step=1, key="guide_length")
    right.number_input(
        "Maximum mismatches", min_value=0, max_value=3, step=1, key="guide_max_mismatches"
    )
    with st.expander("Advanced scoring", expanded=False):
        st.selectbox(
            "Scoring method",
            options=("KIM_2018", "DOENCH_2016"),
            key="guide_scoring_method",
            help="The selected scorer and exact model-window layout are recorded in run metadata.",
        )
        st.caption(
            "Scores are CHOPCHOP model scores, not species-calibrated editing probabilities."
        )
    st.text_input("Output name", key="guide_output_name")

    current_run = None
    if st.button("Design guides", type="primary"):
        if selected is None or targets_snapshot is None:
            st.error("Choose a ready genome and target FASTA first.")
        else:
            try:
                parameters = GuideParameters(
                    profile=PROFILES[str(st.session_state.guide_profile)],
                    pam=str(st.session_state.guide_pam),
                    guide_length=int(st.session_state.guide_length),
                    max_mismatches=int(st.session_state.guide_max_mismatches),
                    scoring_method=str(st.session_state.guide_scoring_method),
                )
                progress_bar = st.progress(0.0, text="Validating guide-design inputs")

                def update_progress(done: int, total: int, target_id: str, status: str) -> None:
                    fraction = done / total if total else 0.0
                    progress_bar.progress(
                        fraction,
                        text=f"Target {target_id}: {status} ({done}/{total})",
                    )

                with st.status("Guide design is running synchronously…", expanded=True) as box:
                    box.write(
                        "The browser session must remain connected until publication finishes."
                    )
                    genome = registry.resolve_for_guide_design(selected)
                    current_run = workflow.run(
                        targets_snapshot.path,
                        genome,
                        parameters,
                        annotation_path=(
                            annotation_snapshot.path if annotation_snapshot is not None else None
                        ),
                        result_id=str(st.session_state.guide_output_name) or None,
                        progress=update_progress,
                    )
                    box.update(label="Guide result published", state="complete")
                progress_bar.progress(1.0, text="Guide result published")
                st.success(f"Completed `{current_run.result_id}`.")
            except (CrisprDrawerError, OSError, ValueError) as error:
                st.error(str(error))
            finally:
                _release_upload("guide_targets_snapshot")
                _release_upload("guide_annotation_snapshot")

    if current_run is not None:
        _render_guide_result(current_run)
    st.info(
        "Runs are synchronous: disconnecting can interrupt an active run and it must be rerun. "
        "Published results persist independently and remain available on the Completed "
        "results page."
    )


def render_homarm(
    registry: GenomeRegistry | None = None,
    workflow: HomarmWorkflow | None = None,
) -> None:
    registry = registry or GenomeRegistry.from_environment()
    workflow = workflow or HomarmWorkflow.from_environment()
    st.title("Homarm complete-donor placement")
    st.caption("Submit one complete donor design per unique multi-FASTA record.")
    manifests, issues = registry.scan_ready()
    _show_registry_issues(issues)
    eligible = tuple(manifest for manifest in manifests if manifest.homarm_available)
    selected = _genome_selectbox(eligible, "Ready Homarm genome", "homarm_genome", None)
    donors = st.file_uploader(
        "Complete-donor FASTA", type=("fa", "fasta", "fna", "fas"), key="homarm_donors"
    )
    donor_snapshot = _immediate_upload(
        donors,
        "homarm_donors_snapshot",
        workflow.scratch_root,
        workflow.limits.max_input_bytes,
    )
    sync_derived_output_name(
        st.session_state,
        donors.name if donors is not None else None,
        workflow="homarm",
        value_key="homarm_output_name",
        source_key="homarm_output_source",
    )
    st.text_input("Output name", key="homarm_output_name")
    current_run = None
    if st.button("Run Homarm", type="primary"):
        if selected is None or donor_snapshot is None:
            st.error("Choose a ready genome and complete-donor FASTA first.")
        else:
            try:
                progress_box = st.empty()

                def update_progress(stage: str) -> None:
                    progress_box.info(f"Progress: {stage}")

                with st.status("Homarm is running synchronously…", expanded=True) as box:
                    box.write(
                        "The browser session must remain connected until publication finishes."
                    )
                    genome = registry.resolve_for_homarm(selected)
                    current_run = workflow.run(
                        donor_snapshot.path,
                        genome,
                        result_id=str(st.session_state.homarm_output_name) or None,
                        progress=update_progress,
                    )
                    box.update(label="Homarm result published", state="complete")
                st.success(f"Completed `{current_run.result_id}`.")
            except (CrisprDrawerError, OSError, ValueError) as error:
                st.error(str(error))
            finally:
                _release_upload("homarm_donors_snapshot")
    if current_run is not None:
        _render_homarm_result(current_run)
    st.info(
        "Runs are synchronous: disconnecting can interrupt an active run and it must be rerun. "
        "Published results persist independently and remain available on the Completed "
        "results page."
    )


def render_results(results_root: Path | None = None) -> None:
    results_root = results_root or StorageConfig.from_environment().results
    st.title("Completed results")
    st.caption("Only fully validated, immutable guide-design and Homarm results appear here.")
    completed, issues = scan_completed_results(results_root)
    for issue in issues:
        st.warning(f"Skipped result `{issue.entry_name}`: {issue.message}")
    if not completed:
        st.info("No validated completed results are available.")
        return
    by_id = {result.result_id: result for result in completed}
    selected_id = st.selectbox(
        "Completed result",
        options=tuple(by_id),
        format_func=lambda key: f"{key} — {by_id[key].workflow} — {by_id[key].created_at}",
    )
    result = by_id[selected_id]
    st.json(result.metadata, expanded=False)
    _download_button(
        result.archive,
        f"Download {result.result_id} ZIP",
        f"result-{result.result_id}",
    )


def _render_guide_result(run: object) -> None:
    st.subheader("Guide result")
    target_rows = [
        {"Target": target.target_id, "Status": target.status, "Failure": target.error or ""}
        for target in run.targets
    ]
    st.dataframe(target_rows, hide_index=True, use_container_width=True)
    for target in run.targets:
        if target.status == "failed":
            st.warning(f"Target `{target.target_id}` failed: {target.error}")
    warnings = read_tsv_rows(run.directory / "warnings.tsv")
    if warnings:
        st.warning(f"The completed run contains {len(warnings)} warning(s).")
        for warning in warnings:
            st.warning(
                f"{warning.get('target_id', 'run')}: "
                f"{warning.get('category', 'warning')} — {warning.get('message', '')}"
            )
        st.dataframe(warnings, hide_index=True, use_container_width=True)
    if run.rows:
        st.dataframe([asdict(row) for row in run.rows], hide_index=True, use_container_width=True)
    _download_button(run.archive, "Download guide-design ZIP", f"guide-{run.result_id}")


def _render_homarm_result(run: object) -> None:
    st.subheader("Homarm evidence")
    statuses = [status.to_tsv() for status in run.evidence.statuses]
    st.dataframe(statuses, hide_index=True, use_container_width=True)
    for status in run.evidence.statuses:
        if status.compatible_count > 1 or status.repetitive:
            st.warning(
                f"Ambiguous placement for `{status.donor_id}`: "
                f"{status.compatible_count} compatible alternatives; {status.diagnostic}"
            )
        elif status.compatible_count == 0:
            st.warning(f"No compatible pair for `{status.donor_id}`: {status.diagnostic}")
    st.info(
        "`descriptive_query_union_fraction` is descriptive alignment evidence only. It is not a "
        "confidence value and never determines compatibility, status, selection, or ranking."
    )
    if run.evidence.pairs:
        st.dataframe(
            [pair.to_tsv() for pair in run.evidence.pairs],
            hide_index=True,
            use_container_width=True,
        )
    _download_button(run.archive, "Download Homarm ZIP", f"homarm-{run.result_id}")


def _download_button(path: Path, label: str, key: str) -> None:
    st.download_button(
        label,
        data=path.read_bytes(),
        file_name=path.name,
        mime="application/zip",
        key=key,
    )


def _immediate_upload(uploaded: object, state_key: str, root: Path, max_bytes: int):
    current = st.session_state.get(state_key)
    if uploaded is None:
        if current is not None:
            discard_upload(current)
            del st.session_state[state_key]
        return None
    try:
        snapshot = refresh_upload_snapshot(
            current,
            uploaded.name,
            uploaded.getvalue(),
            root,
            max_bytes=max_bytes,
        )
    except (OSError, ValueError) as error:
        st.error(str(error))
        return None
    st.session_state[state_key] = snapshot
    st.caption(f"Copied `{uploaded.name}` to unique disposable scratch.")
    return snapshot


def _release_upload(state_key: str) -> None:
    snapshot = st.session_state.pop(state_key, None)
    if snapshot is not None:
        discard_upload(snapshot)


def _genome_selectbox(manifests: tuple, label: str, key: str, help_text: str | None) -> str | None:
    if not manifests:
        st.info(f"No {label.lower()} is available.")
        return None
    labels = {manifest.genome_id: manifest.display_name for manifest in manifests}
    return st.selectbox(
        label,
        options=tuple(labels),
        format_func=lambda genome_id: f"{labels[genome_id]} ({genome_id})",
        key=key,
        help=help_text,
    )


def _show_registry_issues(issues: tuple) -> None:
    for issue in issues:
        st.warning(f"Skipped registry entry `{issue.entry_name}`: {issue.message}")
