# Releasing

The platform is one wheel, `quant-agent-os`, at one version ([decision 0018](decisions/0018-one-wheel.md)).
Quant Toolbox is a second distribution, `quant-toolbox`, a workspace member at the platform's version from 1.0.2 (before, with its own), released
by the same tag ([decision 0027](decisions/0027-quant-toolbox-package.md)); the platform's extras pin it
exactly, and `tests/contract/test_release.py` holds the pin to the toolbox's version.
`tests/contract/test_release.py` checks that the plugin and the changelog name it, and the
server's `serverInfo.version` is this version.

## Scope

Releases are for local use (stdio, the Claude Code plugin) and for a firm's own server behind its
reverse proxy. There is no multi-tenant service ([decision 0023](decisions/0023-no-hosted-service.md)).
Before a server faces the public internet, do the steps in
[security-review.md](security-review.md#before-a-public-endpoint).

## Where releases go

A `v*` tag always creates a **GitHub release** with the wheels and sdists of both distributions, and notes taken from the changelog. Publishing to **PyPI** is opt-in: the `publish` job runs only when
the repository variable `PUBLISH_TO_PYPI` is `true`. Releases are GitHub-only: the owner decided
not to publish to PyPI, so the package names are not registered there.

Without PyPI, install from the tag, for example
`uv tool install --python 3.13 "quant-agent-os[analytics,server,factory] @ git+https://github.com/yuxuzi/quant-agent-os@vX.Y.Z"`,
or use the Claude Code plugin, which runs from the repository.

## One-time setup for PyPI

Publishing registers the package names on PyPI. The names are provisional (see AGENTS.md),
so confirm them before the first PyPI release.

1. On PyPI, add a [trusted publisher](https://docs.pypi.org/trusted-publishers/) for
   `quant-agent-os`: this repository, workflow `release.yml`, environment `pypi`.
2. In GitHub, create the `pypi` environment, ideally with a required reviewer, and set the
   repository variable `PUBLISH_TO_PYPI` to `true`.

No API token is stored in the repository.

## The toolbox wheel

uv resolves `quant-toolbox` from the same checkout when it installs the platform from a git tag, so the
install above, and generated projects (which depend on the toolbox alone, by `subdirectory`), need nothing
more. A wheel file installed on its own also needs the `quant-toolbox` wheel, so `release.yml` builds both
(`uv build --all-packages`), checks that both wheels carry the tag's version, and attaches both wheels and
sdists to the GitHub release. If PyPI publishing is enabled, it uploads both distributions.

## Cutting a release

1. **Check main.** CI is green on every OS and Python version, and
   `uv run python tests/evaluation/agent_efficiency.py` shows no unintended delta.
2. **Set the version** in `pyproject.toml` and `.claude-plugin/plugin.json`, and the toolbox's in
   `packages/quant-toolbox/pyproject.toml` with its pins in the platform's base dependencies and extras. Then run `uv lock`,
   `uv run python scripts/tool_lock.py --update` (every served tool takes the release version, decision 0039), and
   `uv run pytest tests/contract/test_release.py tests/server/test_client_bundles.py`.
3. **Template packs.** Each pack's `quant_agent_os_source` default names `@vX.Y.Z`. A pack whose files
   differ from its last published version, the default included, gets a new version in its
   `pytemplate-pack.toml` (packs keep their own numbers, not the platform's), so one version is one
   content. Before the tag, push the release candidate's branch and run the hub's check on every pack:
   `uv run python scripts/pack_lifecycle.py --source git+https://github.com/yuxuzi/quant-agent-os@BRANCH`
   renders each profile with its defaults and once with each optional component, and runs its lifecycle.
   `BRANCH` must have no `/` (uv reads the rest as part of the repository's address); a commit hash works.
   Then run the customer's path on the same commit:
   `uv run python scripts/qualify_release.py --source git+https://github.com/yuxuzi/quant-agent-os@COMMIT`
   installs the release in a clean home and uv cache, generates every built-in profile and the bundled
   library with `qaos app new --defaults`, runs each project's own checks untouched, and writes
   `qualify-manifest.json`. Any failure stops the release; attach the manifest to the release pull request.
   After the tag, publish each changed pack's mirror at that version, built from the tagged commit (a
   commit whose default names the tag), and list it in one pytemplate-hub pull request.
4. **Changelogs.** Rename `## [Unreleased]` in `CHANGELOG.md` to `## [X.Y.Z] - YYYY-MM-DD`
   (0.1.0's is already dated; correct the date if the tag is later), add a new empty
   `## [Unreleased]` above it, do the same in `packages/quant-toolbox/CHANGELOG.md`, and add the release's section to `docs/tools-changelog.md`.
5. **Merge, then tag main.** `git tag vX.Y.Z && git push origin vX.Y.Z`. The release workflow
   checks that the tag matches the version, runs the tests, builds both wheels and sdists, checks
   them with `twine check --strict`, creates the GitHub release, and publishes to PyPI if
   that is enabled.

## Compatibility promises

From 1.0, [decision 0035](decisions/0035-what-1.0-promises.md) sets them: served tools, a firm's Python names,
the files and settings a firm writes, `qaos` commands, HTTP routes, and run records follow semantic versioning,
and decision 0015's deprecation rule applies (90 days and one minor release before a removal, which is major).
`tests/contract/public_api.lock.json`, the tool lock, and Quant Toolbox's API lock hold them. The run store and
knowledge store upgrade in place, and an older binary refuses a newer store.
