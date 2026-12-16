# CRISPR Drawer

A graphical interface for discovering and picking CRISPR spacer sequences and generating guide RNA sequences.

![Guide picker showing the dnaK annotation track, selected Cpf1 guides and their scores](docs/images/guide-picker.png)

Cpf1 guide selection for *dnaK* in *Komagataeibacter medellinensis* NBRC 3288
(GCF_000182745.2), alongside *recA* and *gyrA* results.

## Quick start

You'll need Docker with Compose, support for Linux x86-64 containers, and an internet
connection for the initial build. During the build, Docker downloads Bowtie from the
pinned CHOPCHOP revision and the DeepCpf1 weights from the authors' repository.
Native ARM64 builds are unsupported.

From the repository root, start the web app with the default settings.

```sh
docker compose up -d --build
```

Open [http://127.0.0.1:8501](http://127.0.0.1:8501).

To change the defaults, copy [`.env.example`](.env.example) to `.env` before starting.

Note that the included homology arm testing is still a work in progress.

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
