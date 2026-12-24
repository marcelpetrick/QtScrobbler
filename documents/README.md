# Project documentation

Start with the [project overview](../README.md) for the application, screenshot, and usage.

| Guide | What you will find |
| --- | --- |
| [Dependencies and setup](DEPENDENCIES.md) | Exact SDK/tool selections and native provisioning |
| [Testing and quality](QUALITY.md) | Full pipeline, diagnostic modes, reports, and package checks |
| [Acceptance and end-to-end](ACCEPTANCE.md) | User workflows, real-process checks, scope, and commands |
| [Architecture](ARCHITECTURE.md) | CLI, GUI, library, storage, network, and device boundaries |
| [API contracts](API.md) | Maintained C++ behavior and generated API documentation |
| [Mutation testing](MUTATION_TESTING.md) | Native Mull campaigns and outcome accounting |
| [Translations](TRANSLATIONS.md) | Catalog maintenance and runtime checks |
| [GitHub Actions](GITHUB_ACTIONS.md) | CI, release qualification, artifacts, and publication |
| [Product vision](visions.md) | The owner's requested product and acceptance criteria |
| [Execution plan](plan.md) | Completed changes, actual measurements, blockers, and next steps |
| [Review findings](REVIEW.md) | Current-state review, verified defects, and their resolution |
| [GitHub About](GITHUB_ABOUT.md) | Published description, topics, and supporting evidence |
| [Contributors](AUTHORS) | Original project authors |
| [Changelog](CHANGELOG) | Current and historical version notes |
| [Qt port history](port_to_qt6.md) | Historical migration assessment |
| [Historical TODOs](TODO.md) | Legacy ideas; the execution plan defines current scope |

Contribution and execution rules stay in [AGENTS.md](../AGENTS.md) at the repository root.

- The [2026-11-17 dependency review](DEPENDENCY_REVIEW_2026-11-17.md) records the earlier upstream audit. See the [dependency inventory](DEPENDENCIES.md) for current pins.
- The [acceptance audit](ACCEPTANCE_AUDIT.md) traces each requirement to evidence and lists open owner checks. It includes the 2026-11-17 history.
- [Python toolchain](PYTHON_TOOLCHAIN.md) documents the selected private interpreter and exact source-wheel bootstrap.
