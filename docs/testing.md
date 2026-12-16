# Testing CRISPR Drawer

## Checks from a clean checkout

The [verification script](../scripts/verify-m0.sh) builds the Docker test target from
a Git archive of the current commit. It refuses a dirty checkout. It covers the Python
test suites and static checks. Browser tests run separately.

The legacy scoring checks have known pre-existing floating-point precision assertion
failures in `tests/legacy/chopchop_scoring_checks.py`, tracked in
[issue #7](https://github.com/jonjoet/crispr-drawer/issues/7). The verification script
stops at a failed command, so these failures prevent its later static checks from
running. Record the failure and any checks that did not run when reporting verification.

For a quick check of the vendored files alone, run this from the repository root
on a system with GNU coreutils. This reads files without executing vendor code.

```sh
(cd vendor/chopchop && sha256sum --check UPSTREAM_FILES.sha256)
```

This checks only the upstream files listed in the manifest. In a checkout,
`vendor/chopchop/bowtie/` contains only `LICENSE`. The [container inventory test](../tests/container/test_vendor.py)
checks the exact file set under `CHOPCHOP_HOME`, including local patches, metadata
and the generated runtime copy. It also verifies the checksums of the
[six Bowtie files](../vendor/chopchop/BOWTIE_FILES.sha256) and
[DeepCpf1 weights](../vendor/chopchop/DEEPCPF1_FILES.sha256) downloaded at build time
and checks the Bowtie programs' executable permissions.

## Browser prerequisites

The scripts in [tests/browser](../tests/browser/) use Node.js, `playwright-core` and
a matching Chromium installation outside the application image. The shared launcher
uses Node's package resolution and Playwright's default Chromium location.

| Optional variable | When to set it |
| --- | --- |
| `PLAYWRIGHT_MODULE` | Point to the absolute module entry file if the package is installed elsewhere. |
| `CHROMIUM_PATH` | Point to a compatible Chromium executable outside the default cache. |

For each run, set `RUN_DIR` to a fresh directory outside the checkout. Create
`RUN.txt` there first with the commit, working-tree state, UTC start time and purpose.
Keep console logs, screenshots and downloads with that run.

## Fixtures and historical checks

The [site fixture](../tests/browser/prepare_site.py), [site checks](../tests/browser/site.mjs)
and [download checks](../tests/browser/verify_site_downloads.py) form a separate test
set that uses synthetic data. Other browser scripts have their own prerequisites.

Eight picker scripts reference an October 2026 result bundle that is absent from
this checkout. Some also expect particular rows, saved state or test controls.
Changing a result ID alone may leave those assumptions unsatisfied.

| Historical coverage | Scripts in `tests/browser/` |
| --- | --- |
| Opening, saving and navigation | `acceptance.mjs`, `open-save.mjs`, `picker_only_link.mjs` |
| Selection and display | `selection.mjs`, `zoom.mjs`, `performance.mjs` |
| Failures and concurrent edits | `failures.mjs`, `races.mjs` |

See the [original picker checks](guide-picker.md#reproduce-verification) for the
fixture assumptions. Record missing data as a skipped check. The [development
archive](development-archive/README.md) describes results for earlier revisions.
