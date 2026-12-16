# Vendored CHOPCHOP provenance

- Upstream repository: <https://github.com/JokingHero/chopchop>
- Upstream commit: `a5638846852368ceb524241261fcfcf774942edf`
- Upstream Git tree: `fc68a7709a9c95bb1780b88c1d11bcf99d8dbfa6`
- Import date: 2026-08-05
- Upstream tracked files: 303
- Deterministic `git archive --format=tar` SHA-256:
  `c5a574f52958dc99cddd17586c0f0cdff8deb84afd4d243f38b4bfb61b222f96`
- Former Bitbucket-origin Software Heritage snapshot:
  `28618896b70e72d6406d686132560360f04d4c07`
- CHOPCHOP license: [Apache-2.0](LICENSE)

## Included files

The tree ID, file count and archive digest above describe the original upstream revision.
Drawer includes a subset. [UPSTREAM_FILES.sha256](UPSTREAM_FILES.sha256) lists the retained
files with their original SHA-256 digests. The upstream [README](README.md) describes
the complete upstream distribution.

| Omitted from this copy | Reason |
| --- | --- |
| inDelphi code and model files | The upstream terms restrict redistribution. |
| DeepCpf1 weights | The local build downloads them from the authors' repository. |
| SVM-light executable, four output tables and two 293T models | The [author requires permission](https://www.cs.cornell.edu/people/tj/svm_light/) to redistribute the executable. The associated data is omitted too. |
| uCRISPR subtree | Optional upstream component excluded from this distribution. |
| Bowtie programs | The local build downloads six files. Debug and inspection tools and `bowtie-buildc` are omitted. |
| `CRISPRoff/` (source, data and bytecode) | Drawer does not expose this optional component. |
| `primer3_core` | Drawer does not expose the optional Primer3 feature. |
| `twoBitToFa` | Drawer does not use the upstream features that read `.2bit` files. |
| `mountain.pl` | Drawer does not use this optional ViennaRNA plotting script. |

## Bowtie distribution

Only the [license](bowtie/LICENSE) is stored in Git under `bowtie/`. The
[Dockerfile](../../Dockerfile) downloads two wrappers and four executables directly
from the [same upstream revision](https://github.com/JokingHero/chopchop/tree/a5638846852368ceb524241261fcfcf774942edf/bowtie).
Docker checks each SHA-256 digest before copying the files into the local image.
See the [third-party notices](../../THIRD_PARTY_NOTICES.md) for the separate wrapper notices.

## DeepCpf1 weights

The [Dockerfile](../../Dockerfile) downloads `models/Seq_deepCpf1_weights.h5` from the
[authors' repository](https://github.com/MyungjaeSong/Paired-Library/tree/dca76241182e29212d9b180f1c08f069da144d54/DeepCpf1/weights)
at a pinned revision. Docker checks its SHA-256 digest before copying it into the local image.

## Container checks

Container checks verify the retained files and the downloads listed in
[BOWTIE_FILES.sha256](BOWTIE_FILES.sha256) and [DEEPCPF1_FILES.sha256](DEEPCPF1_FILES.sha256).
The inventory also requires all three manifests, `UPSTREAM.md`, the
[local patch](LOCAL_PATCHES/0001-scoring.patch) and its [applier](LOCAL_PATCHES/apply.py).
The image generates a separately checksummed `chopchop.runtime.py` and preserves
the original `chopchop.py`.

## Source policy

Do not clone CHOPCHOP during an image build. Changes to upstream files must be narrow compatibility
or failure-reporting patches described in the [original brief](../../docs/development-archive/PROJECT_BRIEF.md),
recorded below and covered by fixed
acceptance tests. Python 3 must never import this Python-2 tree.

## Engine artifact inspection

Inspection of `config.json`, `README.md`, and `chopchop.py` at the pinned commit establishes:

- The governed guide workflow always supplies a target FASTA with `-F` and invokes Bowtie 1 for
  off-target enumeration at `<BOWTIE_INDEX_DIR>/<genome_id>`.
- The required small-genome index consists of the six Bowtie 1 `.ebwt` files for that prefix.
- Upstream `.2bit`, `.gene_table`, isoform, SQL, and transcriptome artifacts serve coordinate/gene,
  GenBank, primer, or isoform paths that version 1 does not expose.
- The registry nevertheless retains normalized reference FASTA/FAI for Homarm, provenance, and
  JBrowse, plus a version-bound minimap2 index if the Homarm policy freezes one.

The untracked deployed `prepare_genome_local.sh` was reported but not supplied. Its existence proves
only that site-local preparation existed; its contents are not evidence and no hidden artifact is
inferred from it. Milestone 2 must exercise the actual engine against the strict published manifest
to close this static enumeration.

## Local patches

`LOCAL_PATCHES/0001-scoring.patch` applies only to the generated runtime copy. Its exact upstream
input SHA-256 is `fd4b499c282ff7975ccf8e56122ba362741fc889c25912e0e39dc9faa0a9c671`; its
patched output SHA-256 is
`468951ab35ae5734f759d2b96cec9991a8925da1fa066dafe72a1c37ba330706`. The
Python-2-compatible applier refuses any other input or output.

The patch:

1. replaces the KIM `args.PAM in "TTTN"` gate with same-length IUPAC-language subset checking;
2. constructs exactly 34 KIM bases for each guide length and marks incomplete boundary context or
   an ambiguous IUPAC base unavailable per candidate instead of padding/shifting a model window or
   abandoning the batch;
3. keeps genuine zero distinct from `NA`, renders available efficiency values with two decimals,
   emits each unavailable candidate's scorer and reason on stderr, and makes selected-scorer
   import/model/load/inference failures fatal with the scorer name;
4. applies the same boundary/fatal split to the pinned Doench 2016 model, rejects an explicitly
   selected Doench scorer with a non-three-base PAM, and retains upstream's rule that Doench alters
   the composite score only when it is the selected scorer rather than under `ALL`; and
5. permits the Python 3 adapter to select a per-run JSON configuration through the explicit
   `CHOPCHOP_CONFIG` environment variable, while retaining upstream's local/default fallback when
   that variable is absent. This supplies the point-of-use-verified Bowtie index directory without
   modifying the immutable vendor tree or broadening any engine algorithm.

The two-decimal efficiency rendering intentionally differs from upstream Cpf1's integer (`%.0f`)
column so small nonzero values remain distinguishable from genuine zero. Guide-table schemas must
preserve the numeric score and use `NA` only for unavailable candidates. The operator fixture
freezes both forms for `gene:581`: raw `96.57281494140625` and deployed integer `97`. Acceptance
checks the raw model result and the documented legacy rounding explicitly.

The Doench compatibility check independently invokes the official
[MicrosoftResearch/Azimuth](https://github.com/MicrosoftResearch/Azimuth) 2.0 release (tag commit
`73522accfde9d609563231efcc5f3b284af78566`) through its public `model_comparison.predict` entry
point. It supplies the same `ACCTATCGATGCTGATGCTAGATAAGGTTG` 30-mer and CHOPCHOP's exact
`Doench_2016_18.01_model_nopos.pickle` asset. Azimuth returns `0.518098527186258`; the patched
CHOPCHOP helper returns the identical percentage `51.809852718626`. The official Azimuth 2.0 sdist
and its otherwise-unneeded import dependencies are hash-locked in
`requirements-azimuth-reference.txt` and installed only in the Docker `test` stage, not the
production runtime.

`tests/legacy/chopchop_scoring_checks.py` runs under the frozen Python 2.7 image. It covers IUPAC
containment, mixed eligible/boundary/ambiguous candidates, unavailable-reason warnings, zero versus
unavailable, missing assets, selected-only Doench composite adjustment, incompatible PAM rejection,
the KIM authors' 23-base example (`55.699310302734`), a local 21-base regression baseline
(`53.469837188721`), the independent operator fixture's 21-base raw/deployed pair
(`96.57281494140625` / `97`), and the independently reproduced Doench window
(`51.809852718626`). A real-engine test also
proves `TTTM` enumerates only `TTTA`/`TTTC`, `TTTN` additionally enumerates `TTTG`/`TTTT`, and shared
candidates receive identical KIM scores. The corrected boundary candidate and the complete 82/83
operator audit are recorded in `tests/fixtures/kim/deployed_fakegene.json` and
`docs/provenance/legacy-deployment.md`.
