# GitHub Actions Setup and Security Controls

## CI runtime

The project CI uses `actions/checkout@v6` and `actions/setup-python@v5`. `checkout@v6` is used to avoid the older Node 20 runtime warning from `checkout@v4` on GitHub-hosted runners.

Do **not** set `ACTIONS_ALLOW_USE_UNSECURE_NODE_VERSION=true`; it is a temporary compatibility switch, not a project fix.

## Dependency Review

GitHub Dependency Review requires the repository's **Dependency graph** capability. On repositories where it is unavailable or disabled, calling the action fails with “Dependency review is not supported on this repository.”

### One-time repository-owner setup

1. Open `Settings` → `Code security and analysis`.
2. Enable **Dependency graph**.
3. If the setting is unavailable, check repository visibility, organization policy and GitHub plan with the repository administrator.
4. After the graph is enabled, open `Settings` → `Secrets and variables` → `Actions` → `Variables`.
5. Create the repository variable:

```text
Name:  DEPENDENCY_REVIEW_ENABLED
Value: true
```

The workflow is intentionally skipped until this variable is set. This prevents an unsupported GitHub capability from blocking every pull request while making the security state visible in workflow logs.

## Later controls

- CodeQL: add after the P1/P2 branch is merged and Code Scanning is available.
- SLSA provenance: add only when the project builds a reproducible release artifact.
