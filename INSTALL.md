# Install eLearnKit Parser 0.1.2

Use Python 3.11 or later. Run these commands in a POSIX shell in a new
project directory.
The pip URL includes the expected SHA-256 digest, so pip rejects a different
wheel even if somebody replaces the checksum file in the GitHub release.

```sh
python3 -m venv .venv &&
. .venv/bin/activate &&
python -m pip install "https://github.com/elearnkit/elearning-parser-python/releases/download/v0.1.2/elearnkit_parser-0.1.2-py3-none-any.whl#sha256=13a8674856fafeaf2ff825c44356acf268547bf5000c04379d4cbd6b50a550d4"
```

## Maintainer procedure for 0.1.2

This release is distributed through GitHub only. Do not run the manual PyPI
workflow for this release.

1. From a clean checkout of the reviewed main commit, run
   `SOURCE_DATE_EPOCH=1797379200 uv build --no-sources --build-constraints release-constraints.txt` to produce the wheel
   and source archive in `dist/`.
2. Check the wheel SHA-256 against the pip URL above. Stop if it differs.
   Install the wheel into a fresh virtual environment, then run
   `python -I -m unittest discover -s tests` from the checkout.
3. Create a GitHub release tagged `v0.1.2` at that commit. Attach
   `elearnkit_parser-0.1.2-py3-none-any.whl`, `elearnkit_parser-0.1.2.tar.gz`
   and a `SHA256SUMS` file for both archives before publishing the release.
4. Verify the public download with the installation commands above.
