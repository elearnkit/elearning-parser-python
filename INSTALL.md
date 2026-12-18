# Install eLearnKit Parser 0.2.0

This release is distributed through GitHub only. Use Python 3.11 or later
and GitHub CLI 2.68.0 or later. Authenticate with GitHub.com using
`gh auth login` or configure `GH_TOKEN` before downloading the wheel.

Run the following commands in a POSIX shell in a new directory. They verify
the wheel's build provenance against the release tag before installing it
in a virtual environment.

```sh
repo=elearnkit/elearning-parser-python
wheel=elearnkit_parser-0.2.0-py3-none-any.whl
gh release download v0.2.0 --repo "$repo" --pattern "$wheel" &&
gh attestation verify "$wheel" --repo "$repo" --source-ref refs/tags/v0.2.0 &&
python3 -m venv .venv &&
.venv/bin/python -m pip install --no-index "$wheel"
```

For a checksum-pinned installation, download the wheel and use the SHA-256
digest from a trusted copy of the release manifest. Pin that digest in your
requirements file. The guide for [0.1.2](https://github.com/elearnkit/elearning-parser-python/blob/v0.1.2/INSTALL.md)
retains its original wheel hash.

## Maintainer procedure

Select the reviewed `v0.2.0` tag in **Publish Python** and keep the
`github-draft` destination. This builds and tests the wheel, creates build
provenance for both archives and stages a draft release with `SHA256SUMS`.
Verify both archives against their attestations and the manifest before
publishing the draft. Record the final wheel digest in the release notes
and website installation guide. Test the commands above after publication.
