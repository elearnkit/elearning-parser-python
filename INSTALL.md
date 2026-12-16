# Install eLearnKit Parser 0.1.1

Use Python 3.11 or later. Run these commands in a new project directory.
The pip URL includes the expected SHA-256 digest, so pip rejects a different
wheel even if somebody replaces the checksum file in the GitHub release.

```sh
python3 -m venv .venv &&
. .venv/bin/activate &&
python -m pip install "https://github.com/elearnkit/elearning-parser-python/releases/download/v0.1.1/elearnkit_parser-0.1.1-py3-none-any.whl#sha256=5210b9543e2e294ee196467d5b3a3c0ce19933b2dfeea4b2abbe6e9a868cdc14"
```
