# Operator-supplied legacy deployment evidence

Date reported: 2026-08-05

This is operator-supplied evidence from the company deployment host. It is preserved for provenance
but was not reproduced locally and does not establish the contents of untracked files.

The operator ran the following inspections in `/app/chopchop` inside the deployed
`chopchop:ATCC13032` container (the concrete container identifier is intentionally not recorded):

```text
git rev-parse HEAD
git status --short
nl -ba chopchop.py | sed -n '3044,3054p'
```

They reported:

```text
a5638846852368ceb524241261fcfcf774942edf
 M config.json
?? prepare_genome_local.sh
```

The numbered source excerpt showed the unchanged KIM condition at line 3049:

```python
if (args.scoringMethod == "KIM_2018" or args.scoringMethod == "ALL") and args.PAM in "TTTN" \
        and not ISOFORMS and args.MODE == CPF1:
```

Interpretation:

- the deployed tracked source commit matches the new vendored commit;
- `config.json` contains site-local path changes and is not treated as upstream source;
- `prepare_genome_local.sh` was untracked, its contents were not supplied, and no requirement is
  inferred from it; and
- the inspection establishes no hidden tracked `chopchop.py` patch.

The user then supplied `fakegene.fasta` and the deployed `fakegene_guides.tsv`, identified the
sequence as a plasmid origin, and explicitly authorized committing both files as non-sensitive
regression fixtures. Exact byte-for-byte copies are preserved as
`tests/fixtures/kim/deployed_fakegene_source.fasta` and
`tests/fixtures/kim/deployed_fakegene_source_guides.tsv`. Their SHA-256 values are
`5d4e39740e73911835f81805854b48b5fa102562a8e73faca4c9365a626ef36d` and
`fb6882b12290b7b7d9b2c27bf7c0774c72531c3f4691806daa15c65cb3c044ad`, respectively.

A permanent real-engine `TTTN` regression registers that FASTA through the genome registry and
reproduces all 83 deployed candidate sequences and locations. For the 82 candidates with complete
context, pinned table scores render with legacy `%.0f` exactly as the deployed integers do, with
zero eligible mismatches. The frozen compatible candidate is `gene:581`: model window
`TTTTTTTAACTGGAAAAGATAAGGCAATATCTCT`, raw score `96.57281494140625`, deployed integer `97`.

The sole intentional difference is boundary candidate `gene:923`. The deployment printed `23` from
its shifted/padded window; the corrected runtime reports `NA` with `KIM_2018 requires 5 downstream
context bases`. This is the one expected correction, not a compatibility failure. The compact
expectation record is `tests/fixtures/kim/deployed_fakegene.json`.
