# CRISPR Drawer

A web app for designing CRISPR guide RNAs in bacterial and yeast genomes. It finds Cas12a (Cpf1) or Cas9
spacers in target sequences with CHOPCHOP, scores them with DeepCpf1 or Rule Set 2, and shows each guide's
position on the target for picking.

![Guide picker showing the dnaK annotation track, selected Cpf1 guides and their scores](docs/images/guide-picker.png)

Cpf1 guide selection for *dnaK* in *Komagataeibacter medellinensis* NBRC 3288
(GCF_000182745.2), alongside *recA* and *gyrA* results.

- **Genomes:** add from an NCBI assembly accession, or upload a FASTA with an optional GFF3.
- **Guide design:** search target sequences (FASTA, optional GFF3) against a registered genome.
- **Picking:** select guides per target, then save and export the selection as tables.
- **Constructs:** assemble selected spacers into scaffold sequences, with optional restriction-site screening.
- **Results:** each run is kept as a bundle with guide tables, GFF3, and a JBrowse 2 view.
- **Homology arm testing** is a work in progress.

## Quick start

Requirements:

- Docker with Compose
- Linux x86-64 containers (native ARM64 builds are unsupported)
- Internet access for the first build, which downloads Bowtie from the pinned CHOPCHOP revision and the
  DeepCpf1 weights from the authors' repository

From the repository root:

```sh
docker compose up -d --build
```

Open [http://127.0.0.1:8501](http://127.0.0.1:8501). To change the port, storage locations, or input limits,
copy [`.env.example`](.env.example) to `.env` before starting (see [operations](docs/operations.md)).

## Documentation

- [Guide picker](docs/guide-picker.md) and [saved selections](docs/guide-selections.md)
- [Application reference](docs/reference.md) and [operations](docs/operations.md)
- [Output conventions](docs/output-conventions.md)
- [Architecture](docs/architecture.md) and [testing](docs/testing.md)
- [Development archive](docs/development-archive/README.md)

## Acknowledgments

Many thanks to [HForrest](https://github.com/HForrest) for prototyping the Docker
setup for CHOPCHOP and the graphical display of spacer locations.

## License and provenance

The [MIT license](LICENSE) covers CRISPR Drawer. Third-party components retain their own
licenses. See the [third-party notices](THIRD_PARTY_NOTICES.md) and
[CHOPCHOP inventory](vendor/chopchop/UPSTREAM.md).
