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

## Bowtie

The local Docker build downloads Bowtie 1 programs from the
[pinned CHOPCHOP revision](https://github.com/JokingHero/chopchop/tree/a5638846852368ceb524241261fcfcf774942edf/bowtie).
The repository retains the [Artistic License 2.0](vendor/chopchop/bowtie/LICENSE)
from that directory. The downloaded wrappers carry separate notices from
Ben Langmead, copyright 2014, under the [GNU GPL version 3](licenses/GPL-3.0.txt)
or later.

## DeepCpf1

The local Docker build downloads the DeepCpf1 weights from the [authors' repository](https://github.com/MyungjaeSong/Paired-Library/tree/dca76241182e29212d9b180f1c08f069da144d54/DeepCpf1/weights).
This repository does not include them.
`chopchop.py` includes code adapted from `DeepCpf1.py`.
