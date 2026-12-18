# Install eLearnKit Parser 0.2.1

## Install from PyPI

Use Python 3.11 or later. In a POSIX shell, create a virtual environment and
install [version 0.2.1](https://pypi.org/project/elearnkit-parser/0.2.1/).

```sh
python3 -m venv .venv
.venv/bin/python -m pip install elearnkit-parser==0.2.1
.venv/bin/python -c 'import elearnkit_parser'
```

## Verify and install a GitHub release

Use GitHub CLI 2.68.0 or later. Authenticate with GitHub.com using
`gh auth login` or configure `GH_TOKEN` before downloading the wheel.

Run the following commands in a POSIX shell in a new directory. They verify
the wheel's build provenance against the release tag before installing it
in a virtual environment.

```sh
repo=elearnkit/elearning-parser-python
wheel=elearnkit_parser-0.2.1-py3-none-any.whl
gh release download v0.2.1 --repo "$repo" --pattern "$wheel" &&
gh attestation verify "$wheel" --repo "$repo" --source-ref refs/tags/v0.2.1 &&
python3 -m venv .venv &&
.venv/bin/python -m pip install --no-index "$wheel"
```

For a checksum-pinned installation, download the wheel and use the SHA-256
digest from a trusted copy of the release manifest. Pin that digest in your
requirements file. The guide for [0.1.2](https://github.com/elearnkit/elearning-parser-python/blob/v0.1.2/INSTALL.md)
retains its original wheel hash.

## Maintainer procedure

Run **Publish Python** on the reviewed `v0.2.1` tag with the
`github-draft` destination. Verify the wheel and source archive against
their attestations and the draft's `SHA256SUMS` before publishing the draft.

Run the workflow on the same tag with the `pypi` destination. It rebuilds
both distributions and publishes them using Trusted Publishing. Verify
the PyPI hashes against that run's artifacts. Each build can produce
different archive hashes. Test both installation paths after publication.
