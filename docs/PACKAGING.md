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

Keep the PinBridge and PyPinBridge release tags identical and use the
matching firmware and example sketches. Build from the exact release
commit, verify that the wheel and source archive versions match the
intended tag, and attach or publish those same verified artifacts.

Once the release is approved and a PyPI project with that name is
available to the maintainer, upload the verified distributions:

```sh
python -m twine upload dist/*
```

Use an authorized PyPI account and token through Twine's credential
prompt or a secure credential manager. Do not put tokens in a command
line, repository or release notes. PyPI publication is separate from
creating GitHub tags and releases. Do not upload a version that has
not been released with matching PinBridge firmware.

The short [package description](PYPI.md) is used on PyPI so its links
work outside the repository. The main README and user guides remain
in the repository and in the source distribution.
