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

The user also reconfirmed that this deployment emits nonzero KIM scores for 21-base Cpf1 guides when
the existing gate accepts the PAM. The exact fixed-input score needed for the compatibility
acceptance test remains a user-owned fixture request.
