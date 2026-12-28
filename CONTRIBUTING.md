# Contributing

## Branches

| Branch | What it is |
|---|---|
| `main` | The latest release. The README's install command downloads from here, so it only changes when there's a release |
| `staging` | Work in progress, tested on a real Car Thing before it's released. It may be broken at times |

New features and fixes go to `staging`. Every so often, once a batch of changes has been tested on the
hardware, `staging` is merged into `main` and released. An urgent fix may be released on its own.

## Versions

`MAJOR.MINOR.PATCH`, set in `installer/rackthing_install.py` (`VERSION`):

- `PATCH` (1.16.1): fixes only
- `MINOR` (1.17.0): new features
- `MAJOR` (2.0.0): changes that need people to do something differently

On `staging` the version ends in `-dev` (for example `1.17.0-dev`), so the config page shows that a test build
is installed. It becomes the plain version number when it's released, and the changelog entry gets its date then.

## Trying `staging`

Install it like a release, but download from `staging`, or better, from a specific commit: GitHub caches files
on `raw.githubusercontent.com` for about 5 minutes, and a commit link always gets that exact version.

```sh
curl -fsSL -o rackthing_install.py https://raw.githubusercontent.com/fordno/RackThing/staging/installer/rackthing_install.py
```

To go back to the release, run the installer from `main` again.

## Tests

```sh
pip install yattag aiohttp psutil
sh tests/run_tests.sh
```

They run the installer against the real upstream kiosk code. See [tests/README.md](tests/README.md).
