# CI and Dependency-Review Baseline

**Research date:** 2026-08-06

GitHub documents matrix-based Python workflows using `actions/setup-python`; using explicit versions makes test environments repeatable instead of relying on a runner default.

- GitHub Docs, *Building and testing Python*: https://docs.github.com/en/enterprise-server@3.14/actions/how-tos/writing-workflows/building-and-testing/building-and-testing-python

GitHub's dependency-review action evaluates dependency changes in pull requests and can fail a workflow when newly introduced dependencies have known vulnerabilities. It should have minimal `contents: read` permission.

- GitHub Docs, *Configuring the dependency review action*: https://docs.github.com/en/code-security/how-tos/secure-your-supply-chain/manage-your-dependency-security/configure-dependency-review-action

## Decisions

1. CI runs on pushes to `main` and pull requests targeting `main`.
2. CI uses Python 3.10, 3.11 and 3.12—the declared support range—not an untested newest runtime.
3. CI runs policy checks before tests: terminology, P0 gate and feature-registry validation.
4. Dependency review is pull-request only and starts with `high` severity. License blocking is deferred until the project defines a license policy.
5. Release provenance/SLSA remains deferred until a reproducible release artifact exists.
