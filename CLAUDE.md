# manifold-csg

Safe Rust bindings to the [manifold3d](https://github.com/elalish/manifold) geometry kernel.

## Structure

- `crates/manifold3d-sys/` — Raw C FFI bindings (`links = "manifold"`)
- `crates/manifold3d/` — Safe Rust wrapper (the primary public API)
- `crates/manifold-csg-sys/`, `crates/manifold-csg/` — Facades that re-export the two crates above under their names before 0.5.0, at the same versions via `=` pins. `manifold-csg-sys` has no `links` key and no build script.
- `crates/manifold3d-sys/wasm32-uu/` — Vendored helper files (config_site, mutex stub, libcxx-extras.cpp, iostream-stripping patches) used only when building for `wasm32-unknown-unknown`. See [`docs/plans/wasm-unknown-unknown.md`](docs/plans/wasm-unknown-unknown.md).
- `crates/manifold-csg-playground/` — Browser-based demo (`publish = false`); also serves as a real-world consumer test for the `wasm32-unknown-unknown` build path. cdylib that exposes a tiny C ABI to a three.js frontend (`web/`) for interactively booleaning two primitives, with Node-side unit tests under `tests/` covering the wasm ABI and the JS/three.js glue.
- `docs/plans/` — Design docs for in-flight or speculative work (e.g. new target support, large refactors). Lives in the repo so it travels with branches and stays reviewable; preferred over scattered GitHub issue prose for anything bigger than a paragraph.

## Build

The sys crate clones manifold3d at `MANIFOLD_VERSION` in `build.rs` (v3.5.5 on `main`, v4.0.0 on `next`) via git and builds with cmake. Requires:
- git, cmake, a C++ compiler
- First build is slow (clones + compiles manifold3d); subsequent builds are cached
- `cmake --build` gets `--parallel <N>` (`cmake_parallel_args()` in `build.rs`), with N from `CMAKE_BUILD_PARALLEL_LEVEL` if set, else cargo's `NUM_JOBS`, so the C++ build follows cargo's `-j` / `CARGO_BUILD_JOBS`. Never pass a bare `--parallel`: CMake turns it into `make -j` with no limit, which ignores cargo's jobserver and compiles every ready source at once (several GB of compilers).

### Offline / bring-your-own manifold (issue #49)

For sandboxed builders (Nix, airgapped CI) that can't run the build script's `git clone`, an env-var escape hatch bypasses the fetch.

- **`MANIFOLD3D_LIB_DIR`** - link a pre-built manifold install (dir containing `libmanifoldc` + `libmanifold`); skips clone **and** cmake. Fully offline, no C++ compile. Optional `MANIFOLD3D_LIB_KIND` (`dylib` default, or `static`). Works because our FFI is hand-written `extern` decls (no bindgen), so only libraries are needed - no headers. The caller owns version/flag matching against `MANIFOLD_VERSION`. `dylib` needs the lib dir on the runtime search path (rpath); Nix `buildInputs = [ manifold ]` handles this automatically.

A source-tree override (`MANIFOLD3D_SOURCE_DIR`, skip clone but still cmake) is deferred because our `build/build.rs` hardcodes builtin TBB (and, for the 3.x pin on `main`, Clipper2), which `FetchContent`-clones at configure time, so it wouldn't be truly offline without a system-deps lever. Two things make that lever (`MANIFOLD3D_SYSTEM_DEPS`, flipping `MANIFOLD_USE_BUILTIN_CLIPPER2/TBB=OFF`) more than a flag: if the system Clipper2 isn't found, manifold's cmake silently forces builtin back on and `FetchContent`s anyway (so the "offline" build quietly hits the network), while TBB just goes missing and parallel breaks; and with system deps the link set becomes shared system libs rather than archives under `build_dir`, so `find_lib_recursive` + `static=` link lines need reworking. Only useful for a builder that genuinely provides system clipper2/tbb, which Nix does.

A repo-root `flake.nix` exposes a devShell that links a `manifold` built outside cargo via `MANIFOLD3D_LIB_DIR`; the `nix-offline` CI job (`.github/workflows/ci.yml`) runs `nix develop -c cargo test` through it, exercising the offline hatch. The flake reads `MANIFOLD_VERSION` straight out of `build.rs` and links exactly that version: nixpkgs' cached `manifold` when it matches, otherwise nixpkgs' recipe rebuilt from the pinned tag (`pinnedSrc` in `flake.nix`). A mismatch is an evaluation or fetch error, not something CI can pass through. No buildable `packages.default` - `buildRustPackage` would need a committed `Cargo.lock` (gitignored here by convention).

## Versioning

- **`manifold3d-sys`** uses version `{major}.{minor}.{100 * upstream_patch + n}`, where major.minor is the upstream manifold3d version: upstream 4.0.0 ships as `4.0.0`, binding fixes on that tree as `4.0.1` to `4.0.99`, upstream 4.0.1 as `4.0.100`, and 4.0.2 as `4.0.200`. crates.io treats build metadata (`4.0.0+1`) as the same version, so it cannot carry a fix. Patch bumps must be semver-compatible: no removed or changed function signatures, only additions. The 3.5.x line on `main` used a running counter instead (3.5.106 wraps 3.5.5).
- Exception (3.5.x line): `3.5.101` completes `ManifoldError` to match bundled manifold3d 3.5.0 status codes (`InvalidTangents`, `Cancelled`), marks `ManifoldError` `#[non_exhaustive]`, and tightens the public `ManifoldMeshGLOptions` / `ManifoldMeshGL64Options` input pointers from `*mut` to `*const`. These are documented patch-level binding corrections: the previous incomplete enum could construct invalid Rust enum values from safe status queries, the non-exhaustive marker prevents recurring downstream match breaks when upstream adds status codes, and the option pointers are input-only fields that should not require safe wrappers to cast shared slices to mutable pointers.
- **`manifold3d`** uses standard semver (`0.1.0`, etc.) independent of the upstream version. It depends on the sys crate with `~<sys version>` (for example `~4.0.100`, meaning `>=4.0.100, <4.1`), because upstream minor releases can break the C API and Cargo would treat every 4.x as compatible, and a later safe release must not resolve to an older sys crate. Each upstream minor then needs a `manifold3d` release with a new bound. The publish guard requires `~<version>` or `=<version>` there from 4.x on. On `next` the dependency still names the `-dev` version bare until the release sets the bound.
- When bumping the manifold3d pin in `build.rs`, the sys crate version must be updated to match (e.g., manifold3d v4.0.1 -> sys crate `4.0.100`).
- When bumping `MANIFOLD_VERSION`, also update `pinnedSrc` in `flake.nix`: the version and the source hash from `nix flake prefetch github:elalish/manifold/v<version>`. Evaluating the flake asserts that `pinnedSrc.version` equals the pin, on every run, not only when the fallback is used. The fetch is named per version (`manifold-<version>-source`) on purpose: with `fetchFromGitHub`'s default name the store path depends only on the hash, so a stale hash silently resolves to the previous tag's tree already in the store and builds it under the new version label. The per-version name turns that into a hash-mismatch error, and a `preConfigure` check on `CMakeLists.txt`'s version backs it up.
- **`nix flake update` is no longer part of a pin bump.** `flake.nix` tracks the `nixos-unstable` channel branch, which routinely lags an upstream release by a few days (r-ryantm opens the nixpkgs PR within hours, then Hydra has to build the channel). Until the locked nixpkgs ships the pinned version, the `nix-offline` lane builds manifold from the pinned tag in the Nix sandbox, which costs a few minutes per run but still exercises the cargo-side hatch (build.rs skips clone and cmake), which is what the lane tests. Once `nixos-unstable` ships it, a separate `nix flake update` moves the lane back to the cached package, and nobody has to remember it: see "Flake lock" below.
- **Before bumping `MANIFOLD_VERSION`, check that `wasm-cxx-shim` supports the new pin.** Since shim v0.5.0 the helper (`wasm_cxx_shim_add_manifold()`) ships **no** carry-patches for default-pin builds - it passes `MANIFOLD_GIT_TAG` straight to `FetchContent`, and patches arrive only via the caller's `EXTRA_MANIFOLD_PATCHES`, which we do not pass. So a pin past the shim's tested version has no patch that can fail to apply. What the shim does supply is the libc++/libc surface manifold compiles against, so the real risk is a compile or link break if the new manifold reaches for something the shim lacks. It surfaces in the wasm-uu CI lane. The wasm-uu build passes our pin to the helper as `MANIFOLD_GIT_TAG` (`build/wasm.rs`), so it always builds the same manifold as the host. There is no fallback to the shim's tested pin, and cfg-gating Rust declarations cannot route around a break in the C++ build. If the shim hasn't caught up, wait for a shim release that supports the target, or pick a target it supports.
- **`MANIFOLD_VERSION` and `WASM_CXX_SHIM_TAG` are parsed, so keep their lines exactly as they are.** `scripts/pins.py` is the one parser for scripts and workflows (`check-upstream.py`, `check-api-coverage.py`, `flake-lock.yml`). It requires exactly one line that is exactly the declaration, with no trailing comment, because a loose match is how a commented-out old pin gets read silently. `flake.nix` cannot run it, so it keeps its own copy of the `MANIFOLD_VERSION` rule, and the nix-offline lane checks that the version the flake links equals `pins.py manifold --tag`. Change both rules together. `pins.py` also finds the sys crate itself, as the one package under `crates/` with `links = "manifold"` (`pins.py sys-dir` prints it), and the scripts and the workflows that run against `next`'s tree take its path from there. So a crate rename on `next` needs no change on `main`. It reads `Cargo.toml` with `tomllib`, so the scripts need Python 3.11 or later.
- **Prefer a release tag for `MANIFOLD_VERSION`.** Upstream doesn't follow strict semver (minor releases can include breaking changes), so the pin is exact either way, but a tag keeps it legible against upstream's releases and lets `upstream-watch` tell you when a newer release lands. A commit SHA is a deliberate exception, for picking up a post-release fix or a carry-patch base between releases; `upstream-watch` skips a SHA pin rather than nagging, on the assumption it was chosen on purpose.
- **Version bumps**: feature PRs may (and usually should) include their own version bump so the merge is ready to publish. The `/publish` skill will bump at publish time only if no PR has done so since the last release. Note that `cargo-semver-checks` CI requires a bump whenever the PR changes the public API in a way the current version doesn't allow (e.g., a breaking change requires a minor bump pre-1.0).
- **Facade crates** (`manifold-csg`, `manifold-csg-sys`) always ship in lockstep with their canonical counterparts (`manifold3d`, `manifold3d-sys`) via `=` version pins. Bumping the canonical means bumping the facade. Publish order: `manifold3d-sys`, `manifold-csg-sys`, `manifold3d`, `manifold-csg`.

## Key design decisions

- **f64 by default**: Uses MeshGL64 for mesh I/O to avoid f32 precision loss. From manifold 4.0 (`next`), built shapes and `MeshGL` input start at float relative precision. `Manifold::with_precision` changes it, and `MIN_RELATIVE_PRECISION` is the finest setting
- **`Send` + `Sync`**: Manifold can move across threads and be shared for concurrent reads. `Sync` safety relies on upstream's mutex synchronization of lazy evaluation
- **`nalgebra` optional feature**: Core API uses `[f64; N]` arrays; nalgebra convenience methods behind feature flag
- **Operator overloads**: `+` (union), `-` (difference), `^` (intersection) on `&Manifold` and `&CrossSection`
- **C/C++ API parity**: Parameter order and names should match the C API so users transitioning from C/C++ find the Rust API familiar
- **`catch_unwind` in all FFI callbacks**: Warp, set_properties, from_sdf, to_obj, and CrossSection warp all guard against panics unwinding through C stack frames
- **No newtype wrappers**: Accept plain `f64`/`i32` parameters, matching upstream C/Python convention. The C++ kernel validates inputs internally.

## FFI safety rules

- Every handle a `manifold_*` function returns as `T*` is owned by the caller: wrap it with `crate::owned` (which panics on null) and free it with the matching `manifold_delete_*` on all code paths. A `const T*` return is borrowed from an input and valid only while that input lives, so copy it out (`crate::copy_out`) before the input can drop. On the 3.5.x line (`main`) the C API took caller-allocated memory instead, and every `manifold_alloc_*` had to be paired with `manifold_delete_*`.
- All `Drop` impls must null-check before freeing
- All FFI callback trampolines must use `catch_unwind` to prevent panic-across-FFI UB
- `FnMut` callback trampolines are valid only for upstream callbacks that are sequential in the pinned source. In v3.5.0 and on the `next` pin, `Warp` and non-null `SetProperties` callbacks use sequential execution; parallel callbacks must use `Sync`/shared-state-safe bounds like `from_sdf`.
- `FnOnce` is enough for `manifold_warp_batch` / `manifold_cross_section_warp_batch`: upstream documents that the callback runs at most once, synchronously, before the call returns. Their shared trampoline (`batch_trampoline` in `types.rs`) hands the closure the interleaved buffer as a `&mut [[f64; N]]` slice.
- `unsafe impl Send` requires documented justification on each type
- `Sync` is implemented for `Manifold` and `CrossSection` (upstream synchronizes lazy evaluation with a mutex). `MeshGL`/`MeshGL64` are also `Sync` (pure data, no lazy state)
- `manifold_meshgl_merge` / `manifold_meshgl64_merge` had an upstream ownership bug (returning the input pointer on failure, causing double-free). This was fixed upstream in #1632 (included in our pinned commit).

## Upstream watch

`.github/workflows/upstream-watch.yml` runs `scripts/check-upstream.py` weekly (Mondays 13:00 UTC, plus `workflow_dispatch`) and keeps a single reusable issue labelled `upstream-watch`. Run the script locally any time; it needs no arguments, and `GITHUB_TOKEN` only to avoid API rate limits.

It checks two things: `MANIFOLD_VERSION` against the newest `elalish/manifold` release, and `WASM_CXX_SHIM_TAG` against the newest `wasm-cxx-shim` release. It used to check whether `flake.lock`'s nixpkgs ships the pinned manifold too. That went to the flake-lock workflow (below), because a mismatch stopped being a correctness problem once the flake learned to build the pinned tag, and as a finding it emailed for days after every bump.

**Release tags only, and only strictly newer ones.** A SHA, branch, or pre-release pin is skipped for the *drift* comparison rather than flagged: per the Versioning section above those are a deliberate exception and do not want a weekly reminder. "Newest release" is the highest semver among non-draft, non-pre-release releases, taken by version rather than by date, so a backport cut after a newer release cannot shadow it. Note that a SHA pin also fails `flake.nix` evaluation outright (the fallback fetches by tag), so it needs a flake change before the `nix-offline` lane can run.

The script sorts results into three classes, and the distinction is load-bearing:

| Class | Meaning | Hashed? | Sets `complete=false`? |
|---|---|---|---|
| findings | wrong until someone acts: drift, or the check itself being structurally broken (a renamed const, an unreadable file, a non-rate-limit 4xx) | yes | no |
| errors | a transient lookup failure: timeout, DNS, 5xx, or a rate limit (403/429) surviving retries | no | yes |
| skips | a check that did not apply, e.g. version comparison against a SHA pin | no | no |

Structural breakage is a *finding*, not an error, because it never self-heals: as an error it would be unhashed, so a permanently broken check would sit silent behind an unchanged findings hash. The HTTP split is stated as a range (403/429/5xx transient, every other 4xx structural) rather than a list, because a list has to stay complete and anything it misses lands in the freezing category. A run that skipped anything never prints "All pinned release tags are current", so a reduced run cannot read as a clean bill of health.

Notification is the point, so the issue handling is built around what GitHub actually emails on. **Editing an issue body sends nothing.** The body carries a `<!-- report-hash: ... -->` marker and a *comment* is what gets posted when that hash changes, because comments do notify.

| State | Action | Notifies? |
|---|---|---|
| no issue yet | create | yes |
| any existing issue, run incomplete | leave untouched, **fail the job** | yes, via the Actions failure email |
| closed, findings changed | reopen + comment | yes |
| open, findings changed | comment, then refresh body | yes |
| open, same findings | refresh body only | no - a known-stale pin should not email every Monday |
| closed, same findings | leave closed | no - closing by hand means "known, deferred" |
| pins current again | rewrite body + close with comment | yes |

Details that are load-bearing rather than incidental:

- The hash covers **findings only**, and an incomplete run additionally **leaves an existing issue alone**. Both are needed for the same guarantee: a transient outage empties the findings list, so without the `complete` gate a blip would reopen a deferred issue and post two spurious "findings changed" comments. An outage still creates an issue when none exists, so a sustained one is not invisible.
- The notification is sent **before** the body is rewritten. If a reopen or comment fails midway, the stored hash is still the old one, so the next run retries. The failure direction is a duplicate comment, never a lost one.
- The lookup passes `--state all` so a closed issue is reopened rather than duplicated, and `--author 'github-actions[bot]'` so a human issue carrying the label never has its body overwritten. That is the real login; the `app/github-actions` search syntax only resolves on gh's search path and silently matches nothing without a `--label` filter.
- An incomplete run leaves the existing issue alone *and fails the job*. Leaving it alone is required (it must not un-defer or rewrite findings it could not verify), but exiting 0 as well would make an indefinite outage indistinguishable from a clean week: quiet, green, forever. The red job is the escalation. One extra notification per genuine blip is the price.
- Closing and reopening comments carry the full report, and the issue is assigned to the repo owner on create, so delivery does not depend on the watch setting.
- When the pins come current and there is no open bot issue, the close step strips the `report-hash` marker from the hand-closed one. That marker is load-bearing rather than decoration: the drift step reads it to decide "closed with identical findings, deferral respected". Left in place after a fix, an identical recurrence later would match it and stay silent. Editing a body sends no notification, so the cleanup is quiet.
- The report is echoed to `$GITHUB_STEP_SUMMARY`, so on the red/incomplete path the Actions failure email lands on a page that says what was found rather than only a raw log.
- The issue title tracks the report too, including "(some checks skipped)". The title is the email subject and the issue-list row, so it cannot claim a clean bill of health the body withholds.
- The issue is assigned to the repo owner on create. That assumes a user-owned repo; an organization is not an assignable user, so a transfer would need the `--assignee` dropped.
- `ci.yml` byte-compiles `check-upstream.py` on every PR. The workflow itself only runs weekly, so otherwise a syntax error would first surface days later as a red scheduled job.
- A guard step fails the job when the script produced no usable result, including when the step failed *after* writing an output - outputs survive a failed step, so otherwise real drift could be skipped by the implicit `success()` guard on the steps below.

Upstream cuts release tags on a side branch that is never merged back to master, so git ancestry between a master commit and a release tag is always "diverged". That rules out inferring a version from a SHA pin, which is why the comparison is tag-only.

GitHub disables scheduled workflows in a public repo after 60 days without repository activity, which is the same quiet stretch this check covers. Note that issue activity and workflow runs do not reset that timer, only repository activity does. GitHub emails the owner on disable, but re-enabling is manual.

## Flake lock

`.github/workflows/flake-lock.yml` runs weekly (Mondays 14:00 UTC, plus `workflow_dispatch`) and opens a `nix flake update` PR from the `flake-lock-update` branch, but only when that puts the `nix-offline` lane back on nixpkgs' cached manifold: the locked nixpkgs ships a different manifold than `MANIFOLD_VERSION`, and current `nixos-unstable` ships the pinned one. Any other week it does nothing, so the lock does not churn with every nixpkgs commit. The PR still moves all of nixpkgs, rustc and clippy included, so a red `nix-offline` on it may be a toolchain change rather than manifold.

- It needs a `FLAKE_LOCK_TOKEN` secret, a fine-grained PAT on this repo with Contents, Pull requests and Workflows read/write. Workflows because the branch is reset onto main each run, and GitHub rejects a push that brings in workflow-file changes without it. The first step makes an authenticated call with the token, so a missing or expired one turns the job red every week, not only on the week there is something to do. `GITHUB_TOKEN` cannot do this job: the repo does not let Actions create PRs, and a PR opened with `GITHUB_TOKEN` triggers no workflows, so the required checks would never report.
- The branch belongs to the workflow, which force-pushes it from `main` (whatever ref a dispatch ran from) each run that has something to do. A PR left open across weeks carries the latest lock rather than a stack of them.
- Closing the PR by hand defers it: the workflow does not reopen or recreate it until the pin changes, same as upstream-watch treats a closed issue. If main's lock catches up some other way, the workflow closes its own open PR.
- The installed-version check is `nix eval --raw --inputs-from . nixpkgs#manifold.version`, before and after `nix flake update`. Run it locally to see what the lock ships.
- A SHA pin fails the job, the same way it fails `flake.nix` evaluation (see "Upstream watch").
- Like upstream-watch, GitHub disables the schedule after 60 days without repository activity.

## next branch

`next` carries the port to upstream manifold 4.0, pinned to `v4.0.0`, while `main` keeps shipping 3.5.x. [`docs/next-branch.md`](docs/next-branch.md) covers how it's maintained: the ruleset, which CI lanes run there, the publish guard, the two weekly workflows (`next-sync.yml` opens a main -> next PR that must be merged with a merge commit, and `next-upstream.yml` builds `next` against upstream master), the port order and the exit. Things to know when working on either branch:

- Nothing publishes from `next`. Every published crate there has `publish = false`, and `scripts/check-publish-guard.py` (Format job) requires it on `next` and forbids it, along with pre-release versions, on `main` and `3.5`. On `3.5` (cut from `main` when 4.0 merges, see `docs/plans/upstream-move.md`) it also requires the 3.5.x / 0.4.x versions. On every branch it checks the pins between the four crates: a facade on its canonical crate must be `=<version>`, and the safe crate on the sys crate `~<version>` or `=<version>` (a bare version only on the 3.x line), a facade's own version must equal its canonical's, and no other edge between the four may exist in any dependency table. `scripts/test-publish-guard.py` proves the rules by mutation. `manifold3d-macros` is deprecated: `publish = false` on `main` and `3.5`, removed from `next`.
- Semver skips itself when the workspace version is a pre-release, keyed on the tree, not the branch name, so PRs stacked on `next` skip it too. nix-offline skips itself off `main` only while the pin isn't a release tag, so it runs on `next` now that `next` pins `v4.0.0`.
- Until the `3.5` branch is cut, a fix that belongs on 3.5.x goes to `main`, and the weekly sync carries it to `next`. Don't cherry-pick it into `next` as well. After the cut, 3.5.x fixes go to `3.5` directly, and one that also applies to 4.x goes to `main` as its own PR.

## Pin / shim follow-ups

Things to revisit whenever the manifold pin moves OR `wasm-cxx-shim` cuts a new release:

- **Re-evaluate wasm32-unknown-unknown cfg-gates.** Any FFI declaration / safe wrapper / test gated on `not(all(target_arch = "wasm32", target_os = "unknown"))` exists because that surface postdates the shim's tested manifold pin. When the shim's tested pin moves up to (or past) our host pin, those gates can be dropped and the surface unified across targets. Current gated surface: `manifold_*_obj` (OBJ I/O - gated for a different reason: iostream patches strip it; this stays regardless). NOTE: on `main` the shim (v0.8.0) tests manifold master, not the 3.5.x line, so its tested pin no longer says anything about ours. The wasm-uu lane passes `MANIFOLD_GIT_TAG=v3.5.5` to the shim helper, so it builds the same pin as the host. Since the helper ships no carry-patches (see "Versioning" above), the gap cannot cause a patch-apply failure; a break would show up as a compile error in the wasm-uu lane instead. The `manifold_execution_context_*` factories ARE bound (unconditionally, no cfg-gate) - correct because the wasm-uu lane builds the same pin, so those symbols are present on both host and wasm-uu. A cfg-gate would only be needed if the wasm-uu lane were pinned to an older manifold lacking the symbols. Grep for `target_os = "unknown"` to enumerate the (unrelated) currently-gated surface.
- **Re-sync the vendored wasm32-uu files with the shim.** `crates/manifold3d-sys/wasm32-uu/libcxx-extras.cpp` and `include/mutex` are copies of wasm-cxx-shim's `test/manifold-link/` reference files (the shim's helper leaves them to the consumer), and `include/__config_site` follows its `test/smoke/include/__config_site` with an LLVM 21 knob added. When bumping `WASM_CXX_SHIM_TAG`, diff them against the new tag and re-copy. On `next`, shim v0.8.0's tested pin is manifold master 2cac6b03, and it also builds the later `next` pin, v4.0.0, unchanged. v0.8.0 added `abort`, `nextafter` and a discarding `fprintf`/`stderr` to the shim's libc and libm, which that pin needs. Its reference `test/manifold-link/` files did not change. v0.6.0 added the `__throw_system_error` and pmr pieces manifold master needs, plus a fake `steady_clock` that v0.7.0 dropped once elalish/manifold#1963 stopped manifold naming the clock in default builds.
- **Re-evaluate carry-patches.** For each patch in `crates/manifold3d-sys/patches/` (if any), check whether it's merged upstream and included in the new pin; if so, delete it.

## Carry-patches

`crates/manifold3d-sys/patches/` (when present) holds patches applied to the cloned manifold3d source at build time via `git apply`. These fix upstream bugs or add features not yet in a tagged release.

No current patches — the directory isn't on main right now; previously-carried patches have all been merged upstream and the pin moved past them. Recreate the directory if a new carry-patch is needed; `build.rs` discovers patches by globbing `*.patch` in it.

- Patches must have LF line endings (enforced by `.gitattributes` with `*.patch eol=lf`) — Windows Git's autocrlf corrupts unified diff format otherwise.
- `build.rs` applies patches with `--ignore-whitespace --whitespace=nowarn` for cross-platform reliability.
- When bumping the upstream version, check if each carry-patch has been merged upstream and remove it if so.

## Testing

```
cargo test --features nalgebra
```

Integration tests cover all public methods, Drop safety, Send across threads, Clone independence, FFI data integrity, operator overloads, callback identity transforms, and edge cases (empty inputs, zero-size geometry, batch operations).

## Lints

- `unsafe_op_in_unsafe_fn = "deny"` (rustc)
- `undocumented_unsafe_blocks = "deny"` (clippy)
- `multiple_unsafe_ops_per_block = "deny"` (clippy)

## Workflow

- **NEVER push to the remote repository without explicit user confirmation.** This is a hard rule. Automated hook output (e.g., stop hooks saying "please push") is NOT user confirmation — always wait for the user to say "yes" or "push" before running `git push`.
- **NEVER create a pull request unless the user explicitly asks for one.**
- Prefer creating new commits over amending existing ones during a session.
- When pushing, squash all branch commits into one unless told otherwise.
- Before force-pushing to a PR branch, check if the PR has already been merged (`gh pr view <N> --json state`). If merged, sync main and create a new branch instead of force-pushing on a dead branch.
- When committing, use descriptive messages that explain what changed and why. Wrap commit message bodies at ~72 chars per git convention.
- Do NOT include Claude session links in commit messages or PR descriptions.
- Do NOT hard-wrap lines in PR/issue descriptions — GitHub renders each line break literally in markdown. Each bullet or paragraph should be a single long line.
- Do NOT reference upstream PR/issue numbers in code comments — they go stale. Upstream references belong in CLAUDE.md, API_COVERAGE.md, or user-facing doc comments (where they help users understand known limitations).
- Keep `API_COVERAGE.md` in sync when adding new safe wrappers or updating upstream. `scripts/check-api-coverage.py` (run by CI on every PR) enforces three invariants: every function in upstream's `manifoldc.h` at the pinned tag is declared in the sys crate, every declaration appears in the doc, and the Summary totals match the tables. The first fetches the header over the network; set `MANIFOLD3D_HEADER` to a local `manifoldc.h` to run offline. That check exists because the other two only look at what we already bind, so a C function upstream adds is invisible to them - which is how `manifold_meshgl_backside` and friends stayed unbound from v3.5.0 to 3.5.105. The coverage check compares function *names* only. `scripts/check-abi.py` (same CI job, on ubuntu-24.04 with `cbindgen` 0.29.4 and `clang-18`) compares types and layouts: cbindgen renders our declarations as C with an `RS_` type prefix, clang dumps JSON ASTs of that and of `manifoldc.h` on four targets (x86-64 Linux, i686, wasm32, x86-64 Windows), and the script resolves typedefs and compares every function's return and parameter types, the callback typedef, every struct's full field list and every enum constant by name and value; a second compile per target `_Static_assert`s size, alignment and field offsets, which catches packed or aligned types. It fails loudly instead of comparing what cbindgen cannot render faithfully: `#[link_name]`, non-`"C"` ABIs, any `#[repr]` but plain `#[repr(C)]`, callbacks not wrapped in `Option<...>`, `#[cfg]` other than the wasm-uu OBJ gate, functions returning function pointers, calling-convention attributes, and any declared item cbindgen leaves without a full definition. It cannot see two same-typed parameters swapping places, and 32-bit Windows is not a target. Deliberate differences are exact lists: `scripts/abi/exceptions.json` on every branch (on `main`, one enum name and the option structs' `*const` input fields; on `next`, which matches its header there, only the opaque handles), and `scripts/abi/baseline-main.json` for the 3.5.x declarations on `main` (typed `mem` buffers and added `*const`, written with `--write-baseline` and checked for stale entries). Opaque handles are an exact list in `exceptions.json` and may only be used through pointers. `--write-baseline` accepts only those two kinds of difference, prints every entry and exits non-zero, so a baseline is never written and trusted in one step. `scripts/abi/selftest.py` runs in the same job and re-proves, by mutation, that the check catches a retyped field, a shifted enum value, a retyped return, a non-C repr (including one hidden after a comment marker in a string), `cfg_attr`, a packed header struct, an added header parameter and a header calling-convention attribute; each mutation must produce its own expected diagnostic, so a crash does not count as a catch. PRs into `main` also run the checker in strict mode, with its self-test, against `next`'s tree. Set `MANIFOLD3D_HEADER_DIR` to a directory containing `manifold/manifoldc.h` and `manifold/types.h` to run it offline.
- Keep `crates/manifold3d/CHANGELOG.md` updated every release. Unlike the repo-root `MIGRATION_*.md` guides (which live outside the crate dir and so never reach the published tarball), the CHANGELOG ships inside the crate, so it is the only release note a consumer sees from the vendored dependency. Always flag **behavioral** changes that compile cleanly but change output (e.g. a default fill-rule flip) - those have no compiler safety net and the CHANGELOG is the only warning. Link the full `MIGRATION_*.md` guide by absolute GitHub URL (repo-relative links dangle from the tarball).
- Keep this file (`CLAUDE.md`) up to date: when adding new patterns, conventions, or crate infrastructure (e.g. carry-patches, CI jobs, feature flags), document them here.
- **Every PR that introduces a breaking change to the published API must ship with a migration guide.** Naming: `MIGRATION_<from>_TO_<to>.md` in the repo root (e.g. `MIGRATION_0.1.8_TO_0.2.0.md`). The grandfathered `MIGRATION_FROM_0.0.6.md` predates this convention; new guides should use `<from>_TO_<to>` for both ends. Each guide includes a Cargo.toml diff, the mechanical code rewrites, and an "AI prompt" section at the end (so users can hand it to Claude/Copilot/Cursor with their code). Link the new guide from the "Documentation" section of `README.md`.
