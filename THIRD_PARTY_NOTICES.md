# Third-party notices

The [MIT license](LICENSE) applies to the original CRISPR Drawer code.
The [vendor inventory](vendor/chopchop/UPSTREAM.md) identifies the CHOPCHOP
revision, retained files and local changes. Paths below are relative to
`vendor/chopchop/`.

## CHOPCHOP

Copyright 2015 CHOPCHOP. See the [upstream notice](vendor/chopchop/LICENSE)
and [Apache License 2.0](licenses/Apache-2.0.txt). Drawer preserves the imported
files and records its own modifications in `LOCAL_PATCHES/`.

## Azimuth

`featurization.py` identifies itself as a modified copy of Microsoft Research's
[Azimuth](https://github.com/MicrosoftResearch/Azimuth). Copyright (c) 2015,
Microsoft Research. All rights reserved. See the [BSD 3-Clause terms and
disclaimer](licenses/Azimuth-BSD-3-Clause.txt).

## CRISPRoff (upstream only)

`CRISPRoff/CRISPRoff_specificity.py` is CHOPCHOP's adaptation of code from
CRISPRoff v1.1.1. Copyright (c) 2018 by the contributors Ferhat Alkan, Anne Wenzel,
Christian Anthon, Jakob Hull Havgaard and Jan Gorodkin. The [upstream source](https://github.com/RTH-tools-admin/crisproff/blob/476857ada36be35ec81980232e1927baa12385ba/CRISPRspec_CRISPRoff_pipeline.py)
specifies the [GNU General Public License version 3](licenses/GPL-3.0.txt)
or any later version. The upstream directory also contains the `energy_dics.pkl` data.

## ViennaRNA (upstream only)

`mountain.pl` is derived from the work of Ivo L. Hofacker and the ViennaRNA
authors at the Institute for Theoretical Chemistry, University of Vienna.
See the [ViennaRNA terms](licenses/ViennaRNA.txt).

## Bowtie

The [Bowtie license file](vendor/chopchop/bowtie/LICENSE) contains the Artistic
License 2.0. The upstream dispatcher carries a separate notice from Ben Langmead,
copyright 2014, under the [GNU GPL version 3](licenses/GPL-3.0.txt) or later.

## Model files

The [CHOPCHOP import](https://github.com/JokingHero/chopchop/commit/138928a8b88709e0ee2963f1eacce04ae3861ece)
attributes the two Doench model files to Azimuth. The original import’s DeepCpf1 weights originate
from the [authors' repository](https://github.com/MyungjaeSong/Paired-Library/tree/DeepCRISPR.info/DeepCpf1).
Redistribution terms for these specific files remain unconfirmed.
