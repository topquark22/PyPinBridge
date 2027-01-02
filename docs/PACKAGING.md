# Packaging and releases

[Documentation index](README.md)

PyPinBridge is a pure-Python library packaged using setuptools and
`pyproject.toml`. The distribution name is PyPinBridge; Python code imports
`pypinbridge`. The package requires Python 3.11 or later. Its pinned
runtime dependencies are installed automatically by pip.

## Install from PyPI or source

For normal use, install the published release into a virtual environment:

```sh
python -m pip install PyPinBridge
```

No repository checkout is needed. See [Getting started](GETTING_STARTED.md)
for platform-specific virtual environment setup.

For source installation from a repository checkout or an extracted
source archive, in a virtual environment:

```sh
python -m pip install .
```

For editable development installs and tests:

```sh
python -m pip install -e ".[test]"
python -m pytest
```

A wheel or source distribution can be installed directly using its
actual path:

```sh
python -m pip install /path/to/distribution.whl
```

No firmware source checkout, C++ toolchain or TinyCBOR installation is
required on the Python host for normal library use. Dependencies may
have their own platform-specific installation requirements. Install
the firmware separately on the microcontroller.

## Build and verify

From a clean repository checkout, activate a virtual environment and
install the release tooling:

```sh
python -m pip install build twine
```

Use an empty `dist/` directory to avoid mixing versions:

```sh
python -m build
python -m twine check --strict dist/*
```

This creates a wheel (`.whl`) and source distribution (`.tar.gz`) in
`dist/`. The wheel contains the importable Python package and distribution
metadata; the source distribution also contains the documentation,
examples, tests and design documents. Build tooling is not a runtime
dependency.

Install the generated wheel in a fresh virtual environment. From
outside the repository, verify the installed library:

```sh
python -c "import pypinbridge; from pypinbridge import GPIO, PinBridge; print(pypinbridge.__version__)"
python -m pip check
```

This must work with no Arduino connected. Run the automated client
tests and the native integration suite described in [Testing](TESTING.md)
before release.

## Versioning and publication

The package version is defined by `pypinbridge.__version__` in
`pypinbridge/__init__.py`. Setuptools derives the distribution version
from this literal; do not put a second version in `pyproject.toml`.

PinBridge and PyPinBridge are released independently. Select a
compatible firmware release and sketch contract, not an identical
release tag. Follow the shared
[versioning and compatibility policy](https://github.com/topquark22/PinBridge/blob/main/docs/COMPATIBILITY.md).
Build from the exact PyPinBridge release commit, verify that the wheel
and source archive versions match its own intended tag, and attach or
publish those same verified artifacts. Test against the compatible
firmware release(s) and record the actual versions and qualification
scope in the shared validation record and release notes.

Once the release is approved and a PyPI project with that name is
available to the maintainer, upload the verified distributions:

```sh
python -m twine upload dist/*
```

Use an authorized PyPI account and token through Twine's credential
prompt or a secure credential manager. Do not put tokens in a command
line, repository or release notes. PyPI publication is separate from
creating GitHub tags and releases. Publish only a new, approved
PyPinBridge version; do not republish an existing version or create
an unnecessary companion firmware tag. Likewise, a compatible
firmware-only release does not require a new Python package.

The short [package description](PYPI.md) is used on PyPI so its links
work outside the repository. The main README and user guides remain
in the repository and in the source distribution.
