# Contributing

Fork the repository, create a branch and open a pull request. Anyone can propose
changes; maintainers review and merge them. Pull requests run read-only checks
without signing credentials. See [GitHub setup](docs/GITHUB_SETUP.md) for branch
protection and the separate maintainer release workflow.

Install Python 3.11+ and Node.js 24, then create and activate a Python virtual
environment. Install development tooling and the browser test runner:

```console
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
npm ci
npx playwright install chromium
```

Run `python -m pytest`, `python -m ruff check .`, `python -m ruff format --check .`,
`npm run check:js`, `npm run lint`, and `npm run test:browser`. Browser tests run a separate
localhost-only camera identity on ports 18080/18443. They use synthetic video,
not the physical camera or microphone. Do not point tests at an active studio.

Keep controls capability-driven and report actual settings separately from
requests. Add focused regression coverage for lifecycle races, authorization,
cross-receiver routing or meaningful camera failures. Do not test by mirroring
implementation details. Stop must release camera/microphone tracks, including
late permission results. First capture must remain a phone action.

Do not commit runtime state, personal access links, certificate profiles, private
keys, logs, device identifiers or screenshots from a real session. Use the source
archive builder described in `docs/RELEASING.md`; it checks an explicit file list.
Report the OS, Python/browser versions and whether a failure used a real device.
Physical Safari support must be reported separately from Chromium test coverage.

Changes are contributed under the MIT license. See `SECURITY.md` for reporting
security issues without posting secrets in a public issue.

Dependabot proposes dependency and action updates weekly. Review their diffs and
CI results; update requirements.lock and requirements-windows-build.lock when
changing pins. These custom pin files must stay consistent with pyproject.toml;
do not assume every lock file is regenerated automatically. App version changes
must update pyproject.toml and src/mobocam/__init__.py together. Workflow filenames
derive release versions dynamically; they need no per-release EXE filename edits.
