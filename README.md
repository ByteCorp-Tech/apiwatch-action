# oxpecker

Watch the third-party APIs your code calls, and find out when one changes under you.

When a vendor retires an endpoint or drops a response field, your repository does not
change. There is no commit, no CI trigger and no signal: the code keeps compiling and
keeps passing tests, right up until it runs against the vendor. This action
manufactures the missing signal.

Add one file, `.github/workflows/oxpecker.yml`:

```yaml
name: oxpecker
on:
  pull_request:
  push:
    branches: [main]
  schedule:
    - cron: '20 7 * * *'

jobs:
  audit:
    if: github.event_name != 'schedule'
    uses: ByteCorp-Tech/oxpecker-action/.github/workflows/audit.yml@bb348cf5882053ef5de11b752c8761ff92a7b054
    with:
      registry: https://oxpecker.example.com
      verify_key: <the publisher's Ed25519 public key>
    secrets:
      token: ${{ secrets.APIWATCH_TOKEN }}

  watch:
    if: github.event_name == 'schedule'
    uses: ByteCorp-Tech/oxpecker-action/.github/workflows/watch.yml@bb348cf5882053ef5de11b752c8761ff92a7b054
    secrets: inherit
```

Pinned by commit SHA, not a tag - tags on this repository are not moved as fixes
land, so a SHA is the only pin that means what it says. Check this repository's
commits for a newer one before a new integration.

One repository secret, `APIWATCH_TOKEN`. Nothing to install.

The registry URL and the verify key are not secrets - a URL and a public key - and
they are inputs so that changing either shows up in a diff rather than silently in
repository settings.

The older shape still works: three repository secrets (`APIWATCH_REGISTRY`,
`APIWATCH_REGISTRY_TOKEN`, `APIWATCH_REGISTRY_KEY`), `secrets: inherit`, and no
`with:` block. `audit` takes the input where you give one and the secret otherwise.
`watch` is unchanged and still takes the three secrets.

`audit` reports on every pull request. `watch` runs nightly, and when a vendor's
surface moves it opens a pull request carrying that change into your own history - so
the audit runs on it and annotates the lines it affects. That manufactured commit is
the whole idea: without it a vendor change produces no trigger at all.

Prefer to drive the action directly, for example inside an existing job:

```yaml
- uses: actions/checkout@v4
- uses: ByteCorp-Tech/oxpecker-action@bb348cf5882053ef5de11b752c8761ff92a7b054
  with:
    registry: ${{ secrets.APIWATCH_REGISTRY }}
    registry-token: ${{ secrets.APIWATCH_REGISTRY_TOKEN }}
    registry-key: ${{ secrets.APIWATCH_REGISTRY_KEY }}
```

## What this repository contains

This action's manifest, `verify_and_run.py`, and two reusable workflows. That is the
whole thing.

The analyser is not here. It is fetched at run time as a signed artifact, and it is
not open source.

That split is deliberate in both directions. The analyser stays closed because the
per-vendor work behind it is the product. The verifier is open because it decides
whether to execute our code inside a runner that has your source checked out, and you
are entitled to read exactly what makes that decision. Code cannot vouch for itself,
so the check lives outside the thing being checked.

## What it verifies before running anything

1. The manifest carries a valid Ed25519 signature from the public key you pinned.
2. The version is the one you asked for, if you pinned one.
3. The downloaded bytes hash to what the signed manifest says.

Any one failing aborts the run. A missing `registry-key` is refused outright rather
than treated as permission to trust whatever arrives - without a pinned key there is
no way to tell our artifact from anyone else's.

## What leaves your CI

Nothing. The analyser runs in your runner and reports there. We see which vendor
surfaces your token fetched, which is what the service is metered on; we do not see
your source, your findings, or your repository contents.

## Inputs

| Input | Required | Default | |
|---|---|---|---|
| `registry` | yes | | Registry base URL |
| `registry-token` | yes | | Bearer token |
| `registry-key` | yes | | Publisher's Ed25519 public key, pinned |
| `version` | no | latest | Pin a release. Pinning turns a replayed old artifact into a refusal rather than a silent downgrade. |
| `command` | no | `audit` | `audit` (read-only) or `watch` (refresh committed snapshots) |
| `path` | no | `.` | Repo root to analyse |
| `offline` | no | `false` | Committed snapshots only; no network |
| `fail-on-findings` | no | `false` | Fail the job when call sites are affected |
| `vendors` | no | all | `watch` only. Narrow the refresh. |

Outputs: `findings` (audit) and `changed` (watch).

## Reading the output

A finding names the vendor, the change and every affected call site. Each site is
marked `traced`, `opaque` or `unresolved`: field-precise, safe-but-broad, or an
endpoint that could not be pinned down.

Read the coverage notes as carefully as the findings. "No call sites resolved for X"
is not a clean bill of health - it means the usage is through a shape this analysis
does not cover, and impact there cannot be ruled out. A clean report means "these
vendors are current", not "every API this repository calls is fine".

## Limits, stated rather than discovered

- GraphQL is not covered. A single endpoint with a query-shaped body defeats the
  (method, path) model this is built on.
- Python and TypeScript only. Other languages are listed as unindexable so the gap is
  visible rather than resembling an absence of usage.
- Response-field tracing is Python-only, so TypeScript findings are endpoint-level.
- No fix is ever applied automatically. That would require validating it against the
  vendor's sandbox first; an unvalidated patch on a payments path is exactly what the
  design forbids.
