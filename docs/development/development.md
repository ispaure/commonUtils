# Developer documentation

commonUtils owns reusable mechanisms; the consuming application chooses workflows,
domain policy, dependency installation and user-facing destinations.

1. [Getting started](getting-started.md): checkout layout, dependencies and first use.
2. [Architecture](architecture.md): subsystem boundaries, state and lifecycle.
3. [Public APIs](public-apis.md): select an interface and understand its contract.
4. [Extension points](extension-points.md): add file types and browser capabilities.
5. [Integration contracts](contracts.md): imports, persistent formats and consumer upgrades.
6. [Maintenance](maintenance.md): validation and documentation responsibilities.
7. [Refactoring safely](refactoring.md): current priorities, existing mechanisms
   to reuse and a contribution loop that preserves consumers.

For your first change, run the disposable example in Getting started, choose its
owning package in the API map, read that contract and find its tests in the
[test-owner map](reference/tests/tests.md#find-a-regression-owner). Validate the
shared behavior and the affected consumer before updating a pin. A library-only
pass cannot establish that an application integrates the change correctly.

Detailed API examples live in the [API reference](reference/reference.md), grouped by source owner.
For interactive workflows, use the [component user guides](../user/user.md).
The [audit record](audit.md) explains the restructuring and remaining uncertainties.
The [indexing and Markdown readability record](readability.md) defines the active
maintenance pass, completion criteria and validation scope.

[Process, diagnostics and presentation owners](lifecycle-owners.md) describes lifecycle boundaries.

[Library overview](overview.md)

## Platform support

Windows, macOS and Linux retain their existing APIs. iOS and Android have portable
runtime mechanisms and optional Toga/native components. Their availability does
not establish device acceptance for a consumer application.
See the [compatibility audit and deployment blockers](mobile-foundation.md).

[Game-port modules](../../ports/Ports.md): infrastructure compiled directly into the
game ports, as a platform-neutral C core (touch layouts, menu navigation, input math,
diagnostics journal, display fit) with [Apple](../../apple/Ports/Ports.md) frontends
(iCloud saves, external display, launcher and settings, input, diagnostics, retail
import, app template) and [Android](../../android/Ports/Ports.md) frontends (launcher
and settings, input, retail import, diagnostics, external display).

[Mobile test guide](mobile-testing.md): manually run the embedded Android/iOS
smoke harness, inspect evidence and distinguish host checks from mobile results.

## Resource integration

Use the [resource runtime map](reference/runtime/resources/resources.md) for storage
contracts and virtual paths, and [Qt resource windows](reference/ui/resources/resources.md)
for picker/editor operation ownership. Shared native browsing and speech lifetimes
are covered in the [native browser](reference/ui/native_browser/native_browser.md) and
[reader controls](reference/ui/readers/readers.md) guides.
