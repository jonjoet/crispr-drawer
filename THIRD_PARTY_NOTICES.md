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

The [CHOPCHOP import](https://github.com/JokingHero/chopchop/commit/138928a8b88709e0ee2963f1eacce04ae3861ece)
attributes both Doench files to Azimuth. They match the following files in
[yesimon's Azimuth fork](https://github.com/yesimon/Azimuth/tree/c31097f06e5ed01c9ef58e760bea5a57f1ea0071/azimuth/saved_models).
The fork's [package metadata](https://github.com/yesimon/Azimuth/blob/c31097f06e5ed01c9ef58e760bea5a57f1ea0071/setup.py)
includes the saved models and declares BSD licensing. Its [license](https://github.com/yesimon/Azimuth/blob/c31097f06e5ed01c9ef58e760bea5a57f1ea0071/LICENSE.txt)
matches the BSD notice above. The corresponding [pull request](https://github.com/MicrosoftResearch/Azimuth/pull/13)
was unmerged at the time of review.

| File in `models/` | File in the fork's `azimuth/saved_models/` | Git blob ID in both trees |
| --- | --- | --- |
| `Doench_2016_18.01_model_full.pickle` | `V3_model_full.pickle` | `41f508f361b4a5ae305aec45d22d78926d41ed1b` |
| `Doench_2016_18.01_model_nopos.pickle` | `V3_model_nopos.pickle` | `45f4856d121ce858bd701e1a98909a3b52a81f0b` |

## CRISPRoff (upstream only)

On 2020-08-28 [CHOPCHOP added its adaptation](https://github.com/JokingHero/chopchop/commit/03037cc5acce3af227ad74bf175cbd7afb3d1cc6)
of CRISPRoff v1.1.1 as `CRISPRoff/CRISPRoff_specificity.py`.
Copyright (c) 2018 by the contributors Ferhat Alkan, Anne Wenzel,
Christian Anthon, Jakob Hull Havgaard and Jan Gorodkin. The [upstream source](https://github.com/RTH-tools-admin/crisproff/blob/476857ada36be35ec81980232e1927baa12385ba/CRISPRspec_CRISPRoff_pipeline.py)
specifies the [GNU General Public License version 3](licenses/GPL-3.0.txt)
or any later version. The upstream directory also contains the `energy_dics.pkl` data.

## ViennaRNA (upstream only)

[CHOPCHOP's modified copy](https://github.com/JokingHero/chopchop/commit/1eff61e32f43a6b003e4725070ff7f5ae7a6efba)
of `mountain.pl` derives from the work of Ivo L. Hofacker and the ViennaRNA
authors at the Institute for Theoretical Chemistry, University of Vienna.
See the [ViennaRNA terms](licenses/ViennaRNA.txt) from [version 2.1.9](https://github.com/ViennaRNA/ViennaRNA/blob/v2.1.9/COPYING).

## Bowtie

The [Bowtie license file](vendor/chopchop/bowtie/LICENSE) contains the Artistic
License 2.0. The upstream dispatcher carries a separate notice from Ben Langmead,
copyright 2014, under the [GNU GPL version 3](licenses/GPL-3.0.txt) or later.

## DeepCpf1

The original import’s DeepCpf1 weights match the [authors' repository](https://github.com/MyungjaeSong/Paired-Library/tree/dca76241182e29212d9b180f1c08f069da144d54/DeepCpf1).
Redistribution permission remains unconfirmed for the weights and for the code
adapted from `DeepCpf1.py` in `chopchop.py`.
