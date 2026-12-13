# a20-tests

Optional unit and integration tests for [A20OS](https://github.com/fQwQf/A20OS).
The test project retains the migrated test-file history. The OS pins a specific
commit at `tests/`; updating the suite is an explicit dependency change.

From an A20OS checkout:

```sh
git submodule update --init tests
make test
make check-driver-host
make check-surface-host     # Requires ASan and UBSan
make tests-help
make check-smoke-cases
make smoke-quickstart
# Equivalent entry point:
make -C tests smoke-quickstart
```

The OS loads `tools/mk/unit.mk` for `make test` and its alias `make host-tests`.
These run five C tests from `unit/` without QEMU. The OS target `make check`
adds manifest and security checks. Normal OS builds do not load this suite.
Test execution still requires the tools selected by the case:
Python, QEMU and the corresponding compiler/runtime/image builders. Initializing
the submodule does not install those dependencies.

```sh
make tests-nightly           # representative RISC-V64 and x86_64 boot tests
make full-host-tests         # original broad host/cross-ABI harnesses
make check-a20-tests         # suite and OS-tool unit tests
make check-integration-host  # original broad host gate aggregate
make tests-release RELEASE_TEST_TARGETS='tests-nightly smoke-abi-linux'
```

`RELEASE_TEST_TARGETS` is an explicit acceptance policy. Physical machines,
multi-node clusters, graphics and failure-injection tests need their appropriate
configuration and must be selected explicitly. Passing the default target is not
a claim that all hardware or subsystems have passed acceptance.

## Boundary

The OS owns build rules, kernel/driver/user-service sources, interactive launch
and observation tools, generated image formats and fast selftests. This project
owns case tables, serial/QMP oracles, fault/recovery harnesses, cross-ABI tests,
stress tests, reference codecs and benchmark orchestration.

The migrated suite is **source-aware**: legacy cases still invoke OS make targets,
compile harnesses against production sources and inspect existing guest output.
This split preserves those checks; it does not remove kernel test hooks or make
all historical cases image-only. The supported legacy layout is this repository
at `A20OS/tests/`. Run commands from A20OS or through this project's Makefile.
Logs and generated images stay under A20OS build directories.

## Historical cleanup

`migration/paths.json` records ownership and the source commit used for extraction.
The OS maintenance command `tools/repo/prepare-test-history.py` prepares isolated
core/test history mirrors, retains OS tag names/types, checks each rewritten tag
against its commit map and checks that no migrated paths survive. It never
rewrites a working checkout or force-pushes. Backups and old-to-new maps belong
outside the OS checkout and must not become refs in the rewritten main repo.
