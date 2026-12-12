---
name: publish
description: Publish crates to crates.io with pre-flight checks
user-invocable: true
---

# Publish

Publish our 4 crates to crates.io with pre-flight validation. The workspace
has two canonical crates (`manifold3d-sys`, `manifold3d`) and two thin
facade re-exports (`manifold-csg-sys`, `manifold-csg`) under the same version
numbers. Facades always ship in lockstep with their canonical counterparts
via `=` version pins.

## Arguments

- No arguments: publish all 4 crates in dependency order
- `--dry-run`: run all checks but don't actually publish

## Pre-flight checks

Run all checks before publishing. Stop on first failure.

### 1. Clean working tree

```
git status
```

Must be on `main` or `3.5` with no uncommitted changes. Refuse to publish from any other branch.

`3.5` was cut from `main` before manifold 4.0 merged (see `docs/plans/upstream-move.md`), and publishes 3.5.x sys and 0.4.x safe crates only. Its own copy of this skill keeps the old publish order, with the `manifold-csg` names canonical. Use that copy there, not this one. On `3.5`, compare against the highest published 3.5.x / 0.4.x version, not crates.io's `max_version`, which will be 4.x / 0.5.x once 0.5.0 ships. Use the sparse index instead of the commands in step 3 (it lists every version, one JSON object per line, and needs no User-Agent). Yanked versions count, because a yanked number can never be published again:
```sh
for c in ma/ni/manifold-csg-sys:3.5. ma/ni/manifold-csg:0.4.; do
  curl -sS "https://index.crates.io/${c%%:*}" | python3 -c "import json,sys; p=sys.argv[1]; v=[json.loads(l) for l in sys.stdin]; print(max((x['vers'] for x in v if x['vers'].startswith(p)), key=lambda s: tuple(map(int, s.split('.')))))" "${c##*:}"
done
``` Tag 3.5 releases from the `3.5` branch.

### 2. Build and test

```
cargo test --features nalgebra
cargo clippy --all-targets --all-features -- -D warnings
```

### 3. Version bump

Version bumps happen at publish time, not in feature PRs. Read CLAUDE.md for the versioning scheme, then:

- **Check if versions have already been bumped** by comparing the workspace + sys crate versions against what's actually published on crates.io:
  ```sh
  # crates.io rejects curl's default User-Agent; it wants one that identifies the caller
  UA="manifold-csg-publish (+https://github.com/$(gh api user --jq .login))"
  curl -sS -A "$UA" https://crates.io/api/v1/crates/manifold3d     | python3 -c "import json,sys; print(json.load(sys.stdin)['crate']['max_version'])"
  curl -sS -A "$UA" https://crates.io/api/v1/crates/manifold3d-sys | python3 -c "import json,sys; print(json.load(sys.stdin)['crate']['max_version'])"
  ```
  Without the `-A`, crates.io returns an error body and the `['crate']` lookup dies with a `KeyError`, which reads like a network blip, not a blocked request. If it fails anyway, the sparse index needs no User-Agent: `curl -sS https://index.crates.io/ma/ni/manifold3d` (one JSON object per line, last is newest).
  If the in-repo version is already ahead of the published version, it's pre-bumped — DO NOT bump again. Subsequent feature PRs ride into the pre-bumped version. (Pitfall: assuming the workspace version is the published version. They diverge whenever a PR includes its own bump, which CLAUDE.md says PRs "usually should" do.)
- If not already bumped:
  - **`manifold3d-sys`**: its version is `{upstream major}.{upstream minor}.{100 * upstream patch + n}`. A new upstream release resets it (upstream 4.0.0 is `4.0.0`, 4.0.1 is `4.0.100`, 4.1.0 is `4.1.0`). Bump `n` when the sys crate changes on the same upstream tree: FFI declarations, the build script, or carry-patches.
  - **`manifold3d`** (workspace version): bump patch for additive changes, minor for breaking changes (pre-1.0, minor bumps can break).
  - **`manifold-csg-sys`** version must match the new `manifold3d-sys` version exactly (= pin).
  - **`manifold-csg`** inherits the workspace version, so bumps automatically. Its `manifold3d` dependency `=` pin must be updated to the new workspace version.
  - Set `manifold3d`'s `manifold3d-sys` dependency to `~<new sys version>` (for example `~4.0.100`, meaning `>=4.0.100, <4.1`). Not the bare version: `"4.0.100"` means any later 4.x, and upstream minors can break the C API. Not `~4.0` either, which would let Cargo pick an older sys crate without declarations the safe crate uses. `scripts/check-publish-guard.py` accepts `~<version>` or `=<version>`. Update `manifold-csg-sys`'s `manifold3d-sys` `=` pin and `manifold-csg`'s `manifold3d` `=` pin. `scripts/check-publish-guard.py` checks these pins.
- Commit the version bumps on a branch, open a PR, and get it merged before proceeding. Branch protection requires this — you cannot push version bumps directly to main.

### 4. Carry-patch audit

For each patch in `crates/manifold3d-sys/patches/`:
- Check if the upstream PR has been merged (use `gh api`)
- If merged AND included in our pinned commit, warn that the patch can be removed
- If the patch fails to apply during build, stop — the pin and patches are inconsistent

### 5. Release notes

`crates/manifold3d/CHANGELOG.md` must have an entry for the version being published. It ships inside the tarball, so it is the only release note a vendored consumer ever sees. See CLAUDE.md for what belongs in it, especially the rule about flagging silent behavioral changes.

If the entry is missing, add it in the same PR as the version bump (step 3). Do not publish without it.

Tagging and the GitHub Release happen after publishing, in Post-publish.

### 6. Dry run

A verified dry run builds the packaged crate against crates.io, so it works only once the crates it depends on are published at the versions it needs. Before publishing anything, dry-run only the crates whose dependencies are already on crates.io (usually just `manifold3d-sys`):

```
cargo publish --dry-run -p manifold3d-sys
```

Each of the other three depends on a crate this release also bumps (`manifold-csg-sys` and `manifold3d` on the new `manifold3d-sys`, `manifold-csg` on the new `manifold3d`). Dry-run each one right before publishing it (see "Publish" below), once the crate it depends on is in the index. Until then, `cargo package --list -p <crate>` covers the file list.

For each crate, check:
- **Crate size** — warn if over 500KB (we don't vendor C++ source, so it should be small)
- **File list** — `cargo package --list -p <crate>` — verify no secrets, build artifacts, or unnecessary files are included
- **License files**: `LICENSE-APACHE` must be present in all four. `manifold3d-sys` from 4.0.1 also ships `wasm32-uu/LICENSES/` (`LICENSE-musl`, `LICENSE-llvm`, `README.md`), and its license field is `Apache-2.0 AND MIT AND Apache-2.0 WITH LLVM-exception`. The other three are Apache-2.0.

### 7. docs.rs build simulation

```
DOCS_RS=1 cargo doc --no-deps --features nalgebra \
  -p manifold3d-sys -p manifold3d -p manifold-csg-sys -p manifold-csg
```

Must build without errors. docs.rs runs with `--network=none`, so `build.rs` must detect `DOCS_RS` and skip the C clone/build.

### 8. API stability check

Before first publish or any version where the public API changed:
- List all `pub` items in `manifold3d` — are any provisional or likely to change?
- Flag return types that lock us in (e.g., `Vec<f64>` vs a newtype)
- Remind: once published, the API is semver-locked. For pre-1.0 crates (`0.x.y`), minor bumps (`0.1.0` → `0.2.0`) can contain breaking changes, but patch bumps (`0.1.0` → `0.1.1`) must be backwards-compatible. Post-1.0, breaking changes require a major bump.

### 9. Documentation

```
cargo doc --features nalgebra --no-deps
```

Must build without warnings. Spot-check that crate-level docs render correctly.

## Publish

Only after all checks pass. **Always get explicit user confirmation before running `cargo publish`.**

### Order matters

Dependencies must reach crates.io before their dependents:

1. `manifold3d-sys` (no internal deps)
2. `manifold-csg-sys` (facade of `manifold3d-sys`)
3. `manifold3d` (depends on `manifold3d-sys`)
4. `manifold-csg` (facade of `manifold3d`)

Between each publish, crates.io may take a moment to index the new version. If the next publish fails with "no matching package", wait and retry. Before each of the last three, run its `cargo publish --dry-run -p <crate>` (see "Dry run") once the crate before it is indexed.

```
cargo publish -p manifold3d-sys
cargo publish -p manifold-csg-sys
cargo publish -p manifold3d
cargo publish -p manifold-csg
```

### Post-publish

A publish is not finished when `cargo publish` returns. Users watching the repo see the Releases page, not crates.io, so skipping the release step means the feature looks unshipped no matter what is on crates.io. This has actually happened here: v0.3.1 through v0.3.3 were published and tagged but had no GitHub Release for two months, and the reporter on #49 asked for a "release bump" for a feature that had been live since 0.3.1.

**1. Tag.** Use the `manifold3d` version number; facades share the workspace version.

```
git tag -a v<version> -m "Release <version>"
git push origin v<version>
```

The tag must be annotated (`-a`). A GitHub Release inherits its `created_at` from the annotated tag's tagger date, and the Releases page sorts on `created_at`. A lightweight tag loses that.

**2. GitHub Release.** Write the notes to a file first, then create it. Get user confirmation before creating, since this is an externally visible write.

```
gh release create v<version> --verify-tag --latest --title v<version> --notes-file <file>
```

- `--verify-tag` fails if the tag does not exist rather than silently creating one.
- Pass `--latest` explicitly. When backfilling several releases, the older ones need `--latest=false` so the newest keeps the marker. A 3.5.x release from the `3.5` branch also takes `--latest=false` once a 0.5 release exists.
- Write the notes rather than relying on `--generate-notes`. Source them from the CHANGELOG entry and the merged PR bodies. Cover: what changed and whether it is additive or breaking, a usage snippet for anything with a non-obvious entry point (env vars, build levers), and credit by @handle to anyone who filed the issue or sent the fix.
- Link migration guides by absolute URL, and match the existing releases' section layout (`### Additions`, `### Fixes`, `### Raw sys (...)`, `### Credit`, then the compare link).

**3. Verify.**

- All 4 crates appear on crates.io at the new version, and docs.rs builds succeed for all 4.
- Every tag has a release: compare `git tag` against `gh release list`. Any tag missing a release is a backfill to cut.
- If any issues were closed by this release, comment on them with the version and a link (ask before posting).

## Rules

- **NEVER publish without explicit user confirmation** — dry run is the default mindset
- **A release is not done until the GitHub Release exists.** crates.io and the tag are two of three steps; report the publish as incomplete until the release is cut.
- Do NOT publish from a dirty working tree or from any branch but `main` or `3.5`
- Do NOT publish if tests or clippy fail
- If any publish succeeds but a later one fails, report this clearly — published versions can only be yanked, not deleted. Common failure: facade fails because its canonical isn't indexed yet; retry after a delay.
- Sys crate patch bumps must be semver-compatible (additions only)
- Facade crates must always share the exact version of their canonical counterpart (`=` pin in Cargo.toml enforces this)
