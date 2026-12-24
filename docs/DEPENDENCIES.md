# Runtime dependency licenses

Direct dependency license metadata from the pinned runtime versions:

| Dependency | Version | Declared license |
| --- | --- | --- |
| aiohttp | 3.14.5 | Apache-2.0 AND MIT |
| cryptography | 50.0.2 | Apache-2.0 OR BSD-3-Clause |
| filelock | 4.7.0 | MIT |
| platformdirs | 4.16.0 | MIT |
| qrcode | 8.3.1 | BSD-3-Clause |

The MoboCam source archive does not vendor these libraries. Python installs them
separately according to pyproject.toml; requirements.lock records the tested
runtime closure, including transitive packages. Consult each installed
distribution's metadata/license files for its full terms. JavaScript development
tools are declared separately in package-lock.json and are not app dependencies.
The standalone Windows executable bundles Python and runtime dependencies.
Its `--licenses` command prints the embedded full notices; the portable ZIP
also contains `THIRD-PARTY-NOTICES.txt`. The build preserves CPython, dependency,
PyInstaller/bootloader and both bundled OpenSSL license texts. Build-tool pins
are separate in requirements-windows-build.lock. See [Windows](WINDOWS.md) for
the build process and exact-artifact checks.
