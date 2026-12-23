# commonUtils contributor guidance

Read [architecture](docs/development/architecture.md),
[extension contracts](docs/development/extension-points.md) and
[integration contracts](docs/development/contracts.md) before changing shared interfaces.

- Keep application workflows, plugin discovery and dependency policy in consumers.
- Use canonical direct module imports and preserve namespace isolation, established public interfaces,
  persisted formats and cooperative UI shutdown. Do not infer stability from names.
- Flat UI forwarding modules have been removed. Use the grouped UI packages for imports
  and patch targets; do not recreate legacy aliases.
- Update the owning API guide for contract changes and `docs/user/` for
  shared interactive behavior. Follow [documentation ownership](docs/development/maintenance.md).
- Keep README concise; cross-cutting developer guidance lives in `docs/development/`,
  API references in `docs/development/reference/`, and user guides in `docs/user/`.
- Every wiki page starts with an H1 title. Every folder has a same-named landing
  linked by its parent; `docs/docs.md` is the shared wiki root. Source-local
  README/user_docs files remain short compatibility links, not duplicate guides.
- Swift packages live in `apple/` ([guide](docs/development/reference/apple/apple.md)). Keep files
  listed in `apple/legacy-sources.txt` iOS 12-safe, and check them with the type-check in that guide.
- Validate with isolated fixtures/caches and relevant shared/consumer tests. Report
  unavailable platform/consumer checks explicitly. See [testing](docs/development/reference/tests/tests.md).

## Keep the library generic

commonUtils is vendored by many apps and game ports, and it names none of them.

- Code, comments, tests, fixtures, docs, commit messages and branch names describe
  behaviour, not who uses it: write "default" or "for games that list saves by file
  date", not a project's name. Use neutral fixture names (`Sample`, `example`, `puzzle`).
- Adoption notes, migration steps tied to one project, and consumer-specific checks
  belong in that consumer's repository.
- Wire and stored values that already exist keep their spelling for compatibility,
  even when it reads as a name (the relay's routing and handshake identifiers). Don't
  add new ones.
- Before you commit, read the diff and the message for the names of the projects that
  vendor commonUtils, including the one you are working from.
- Don't rewrite published history: every consumer's pin points at it.

## Branch workflow

Work on the current development branch by default. Create a separate branch only
when there is a concrete reason, such as isolating concurrent work or a risky
experiment; do not create `codex/*` branches automatically.
