# Moving the Rust bindings into elalish/manifold

Status: draft. The decisions on our side are made. What is left are design
details we can settle while building, and the questions for upstream at the
end. Each section states what was decided and why.

## Goal

The Rust bindings live in `elalish/manifold` next to the C, Python and JS
bindings, build from the same tree, and ship with upstream releases. This repo
then stops being where the code lives.

We keep the cargo packages. The move is also a chance to drop what only exists
because we live outside upstream, and to clean up names and versions.

## What exists today

Crates (all owned on crates.io by zmerlynn). Phases 0 to 2 below are done:
`main` ships the 4.x line, and the protected `3.5` branch the 3.5.x line.

| Crate | Role | 4.x line (`main`) | 3.5.x line (`3.5`) |
|---|---|---|---|
| `manifold3d-sys` | raw FFI. On 3.5.x a facade of `manifold-csg-sys` | 4.0.0, wraps upstream 4.0.0 | 3.5.106 |
| `manifold3d` | safe API. On 3.5.x a facade of `manifold-csg` | 0.5.0, independent semver | 0.4.2 |
| `manifold-csg-sys` | facade, `=` pin on `manifold3d-sys`. On 3.5.x the real crate | 4.0.0 | 3.5.106, wraps upstream 3.5.5 with a running patch counter |
| `manifold-csg` | facade, `=` pin on `manifold3d`. On 3.5.x the real crate | 0.5.0 | 0.4.2 |
| `manifold3d-macros` | deprecated proc macro | removed | 0.0.4, `publish = false` |
| `manifold-csg-playground` | browser demo, `publish = false` | - | - |

The `manifold3d` names were first published by NickUfer in 2024. The
history of the 4.0 port is on the `next-history` tag.

The sys build script clones upstream at `MANIFOLD_VERSION` and builds it with
cmake (skipping the build under docs.rs), or links a prebuilt library via
`MANIFOLD3D_LIB_DIR`. For `wasm32-unknown-unknown` it builds the same clone
with a small toolchain file, and supplies the C and C++ runtime manifold
needs from the crate itself (`wasm32-uu/` and `src/wasm_uu_rt.rs`).

Upstream: Apache-2.0. Bindings under `bindings/{c,python,wasm}`, each behind a
CMake option. Versions are set by one Prepare-release workflow. PyPI and npm
publish from CI on a GitHub release, in lockstep with the C++ version (3.5.5
today). 3.5.x patch releases come from `v*-release` branches.

## Decisions

### 1. What moves, and when

- The `next` port (the 4.0 API) moves, not 3.5.x.
- 4.0 ships from this repo first. When upstream tags v4.0.0, `next` pins it,
  merges into `main`, and we publish `manifold3d-sys` 4.0.0 and `manifold3d`
  0.5.0 (plus the facades) the way we publish today. That kept the exit in
  `docs/next-branch.md` (now on the `next-history` tag), and Rust 4.0 ships
  within days of upstream 4.0.
- The rename, the env var renames and Apache-2.0 land on `next` before that,
  so users take one break, at 0.5.0, not a second one at the move.
- The move then happens without a deadline. Upstream's new infra is proven
  with dry runs before it publishes anything.
- The cutover is the first upstream release tag that contains
  `bindings/rust/`. v4.0.0 predates the import, so it cannot be one. Until
  that tag, 4.x fixes land here first and publish from here. Each one also
  lands on the fork branch before the upstream merge, and as a paired PR on
  upstream master after it. Upstream tags releases on branches that never
  merge back into master, so a fix on master is not yet a fix in the tag.
  The cutover release branch must be cut from a master commit that has every
  paired fix, or each missing one is backported to it before the tag. The
  freeze checks this (section 9), so the cutover tag carries every fix
  released here. At that tag upstream publishes all four crates,
  bumping the safe ones too, so both release units run the upstream path once.
  After it, 4.x fixes land upstream only and this repo publishes no 4.x.
- The cutover covers 4.x only. 3.5.x patches publish from a protected `3.5`
  branch here until the archive. Before that branch is cut, the publish guard
  and the publish skill learn per-branch rules:
  - `3.5`: the sys pair is 3.5.x and the safe pair 0.4.x, with valid `=` pins,
    and only those four crates are publishable. The old publish order stays
    there.
  - `main` before `next` merges: as today, 3.5.x and 0.4.x.
  - `main` after `next` merges, before the freeze: the four 4.x-line crates
    are publishable.
  - `main` after the freeze: those four must be `publish = false`.

  These rules land on `main` before the cut (phase 1), so `3.5` starts with a
  guard that checks it, a publish skill that accepts it, and CI that runs on
  it. Today the guard skips any branch but `main` and `next`, and the skill
  refuses any branch but `main`.
- Upstream hosts, zmerlynn maintains. Upstream maintainers are not expected to
  fix Rust code.
- Prep is staged: on `next` here first, then in a branch of a fork of
  `elalish/manifold`. See "Phases".

### 2. Layout

`bindings/rust/` is a self-contained cargo workspace, beside `bindings/python`
and `bindings/wasm`. Nothing cargo-related goes at the repo root, except the
workflows, which GitHub only reads from the root `.github/workflows/`.

The `-sys` build script picks its C++ source in this order:

1. an explicit source dir, set by the workspace's `.cargo/config.toml` in-tree
2. the bundled copy, whenever the crate is a packaged one
   (`.cargo_vcs_info.json` present). A packaged crate never probes its
   surroundings, so a vendored copy nested in a manifold checkout builds its
   own versioned source, not the checkout.
3. otherwise a probe: from `bindings/rust/crates/manifold3d-sys/` the repo root
   is `../../../..`, canonicalized and checked against several sentinels (the
   root `CMakeLists.txt`, `src/CMakeLists.txt`, `bindings/c/CMakeLists.txt`).
   `../../..` is `bindings/`, which has a `CMakeLists.txt` of its own.

It also emits `rerun-if-changed` for the C++, CMake and TBB inputs it uses.
Today it only tracks Rust-side paths, so a cached build could keep a stale
native library.

### 3. What a published `-sys` crate builds from

The `-sys` crate bundles the C++ source, so builds need no network, on every
target.
That is the usual `-sys` pattern (`libsqlite3-sys`'s `bundled`, `openssl-sys`'s
`vendored`, `libgit2-sys`, `zstd-sys`), with an escape hatch to a prebuilt
library. It matters for offline, Nix, Bazel and other sandboxed builds. It is
not about docs.rs: the build script already skips the native build there, and
keeps doing so.

- manifold: the files its CMake build needs, including `bindings/CMakeLists.txt`
  and `bindings/c/`, the root `CMakeLists.txt` and `cmake/`, plus its `LICENSE`.
- oneTBB: vendored too, at the tag upstream itself pins (`GIT_TAG` in
  `cmake/manifoldDeps.cmake`, v2022.3.0 today). The staging tool reads that tag,
  so we follow upstream's TBB choice instead of tracking TBB ourselves. It
  includes oneTBB's top-level `CMakeLists.txt`, `LICENSE.txt` and
  `third-party-programs.txt`, and goes in through `FETCHCONTENT_SOURCE_DIR_TBB`,
  so upstream's cmake is unchanged. The license files are re-audited whenever
  the TBB tag moves.
- Nothing extra for wasm32-unknown-unknown. Its runtime is already part of the
  `-sys` crate: `wasm32-uu/` (C headers trimmed from musl, with
  `wasm32-uu/LICENSES/LICENSE-musl`, and the libc++ ABI glue) and
  `src/wasm_uu_rt.rs`. It ships in the `.crate` like any other crate file.
- Size: about 0.3 MB gzipped for manifold's sources and 0.6 MB for oneTBB's
  `src/`, `include/` and `cmake/` (the full oneTBB tarball is 6.8 MB). Those
  are estimates. The real limit is on the compressed `.crate`, and CI checks
  that.
- `MANIFOLD3D_LIB_DIR` still links a prebuilt manifold instead.
- Releases from this repo (4.x before the cutover) keep today's git fetch.
  Bundled source arrives with the first upstream release. For users that is
  additive: the same build, now also offline.

Packaging is one staging tool, used by CI and by publishing. Cargo has no
pre-package hook for copying outside files in, and copying into the tree makes
it dirty. It has two modes:

- **PR mode** stages the checked-out commit's C++ source. It runs on every PR
  that touches a packaged path, and its output can never be published. Its
  coverage step only reports, since coverage is advisory on PRs (section 8).
- **Release mode** takes an immutable upstream tag, resolves it and the oneTBB
  tag to full commit IDs, and refuses a tag whose commit differs from what an
  earlier run recorded.

In either mode the tool:

1. creates a clean temporary workspace at the reviewed Rust commit
2. copies manifold and oneTBB at their resolved commits, using an
   explicit `include` allowlist
3. runs `cargo package`, checks the `.crate` size and file list, and asserts
   the license files are present
4. runs the API coverage and ABI checks against the staged headers, since the
   Rust commit and the C++ commit can differ (a sys fix on a backport branch).
   Coverage fails the run in release mode only.
5. builds from the extracted `.crate` with the network denied and
   `MANIFOLD_DOWNLOADS=OFF`, with and without `parallel`, and runs the safe
   crate's tests against that build. The same `.crate` also builds offline
   for wasm32-unknown-unknown, with the zero-import and smoke checks, since
   that build reads the same bundled manifold source.
6. records the Rust, manifold and oneTBB commits in the package, and the
   `.crate` checksum in the run

wasm32-unknown-unknown gets the same local or packaged manifold source, since
its build configures the same source dir the host build picks (section 2), so
host and wasm always build the same tree.

### 4. Names

- `manifold3d` and `manifold3d-sys` hold the code, matching upstream's PyPI
  name. `manifold-csg` and `manifold-csg-sys` become facades with `=` pins and
  keep shipping, so the old package and crate names stay available for new
  releases. Upgrading across versions is still breaking as usual: `"0.4"`
  requirements stay on the 3.5 line until a user asks for 0.5.
- `manifold3d-macros` does not move. Its last version stays on crates.io with
  its deprecation note.
- Crate-internal names switch to `manifold3d`: `MANIFOLD_CSG_LIB_DIR` becomes
  `MANIFOLD3D_LIB_DIR`, and likewise `LIB_KIND`, `NO_SCCACHE` and the tooling
  vars. No fallback. If an old name is set, the build script fails with a
  message naming the new one, so an upgrade never quietly ignores a setting
  and compiles the bundled C++ instead. The build script emits
  `rerun-if-env-changed` for each old name too, so setting one after a cached
  build still fails. The Python tools reject their old names the same way. The features (`parallel`, `nalgebra`,
  `unstable-wasm-uu`) have no `csg` in them and stay.
- Exception: the `links` key stays `"manifold"`, on `manifold3d-sys` only. It
  names the native library, not the package. Cargo allows one package per
  `links` value in a graph, and that is what stops a 3.5 sys crate and a 4.0
  sys crate from linking two incompatible copies of the same `manifold_*`
  symbols into one binary. The `manifold-csg-sys` facade has no `links` and no
  build script, only a re-export.
- Cargo passes `links` metadata only to direct dependents. So
  `DEP_MANIFOLD_LINK_ARGS`, which emscripten users read in their build script,
  reaches `manifold3d` and anyone depending on `manifold3d-sys` directly, but
  not through `manifold-csg-sys`, `manifold-csg` or `manifold3d`. The README
  tells emscripten users to add a direct `manifold3d-sys` dependency, whichever
  API crate they use. CI has a consumer fixture for each of the four entry
  paths.

### 5. Versions

- `manifold3d-sys` follows upstream and is built only from upstream release
  trees. Its patch is `100 * upstream_patch + n`: upstream 4.0.0 ships as
  `4.0.0`, binding fixes on that tree as `4.0.1` to `4.0.99`, upstream 4.0.1 as
  `4.0.100`, and 4.0.2 as `4.0.200`. crates.io treats `4.0.0+1` as `4.0.0`, so
  build metadata cannot carry a fix. The `manifold-csg-sys` facade uses the
  same numbers. This replaces today's running counter, where 3.5.106 wraps
  3.5.5.
- `manifold3d` keeps its own semver and can release against a published
  `-sys`. Its first 4.0 release is 0.5.0, from this repo. 1.0 waits until the
  API settles. Its docs and README say which upstream version each release wraps.
- Upstream minor releases can break the C API, but Cargo treats every 4.x
  `-sys` as compatible. So `manifold3d` depends on `-sys` with a minor bound
  on the version it was built against, such as `~4.0.100`
  (`>=4.0.100, <4.1`), which the publish guard enforces. Every upstream minor then needs a safe release
  with a new bound: 0.5.x if the safe API is unchanged, 0.6 if it breaks. The
  `-sys` docs tell direct users to depend with `~4.0` too, since `"4.0.0"`
  means `<5`.
- We propose that 4.x minors change the C API additively only: new functions
  and types, no removals or signature changes, with breaks waiting for 5.0.
  3.4 and 3.5 both removed or changed C functions, so this would be new. The
  current ABI check cannot enforce that: it compares our Rust declarations
  with one header, so a PR that changes a C signature and the Rust side
  together passes. Enforcing it needs a new check that compares the PR's
  header with the latest 4.x tag's, allowing additions and rejecting removed
  or changed functions, callbacks, enum values and layouts. If upstream agrees
  and that check exists, `manifold3d` depends on `-sys` with `^4` and releases
  only when it wants to. Until then the `~4.0` rule above stands (question 1).
- After the cutover, Rust-only fixes to an already-tagged tree go on a short
  backport branch cut from that tag, which by then contains `bindings/rust/`,
  and publish from there. No standing 4.x release branch is needed for Rust.

Why not match upstream's number, as PyPI's `manifold3d` and npm's
`manifold-3d` do: Cargo resolves `^4.0` to any 4.x, so a lockstep safe crate
would hand upstream's minor-release breaks to users through `cargo update`,
and a Rust-only break would have no number to go to. The usual split for C
library bindings is ours: `git2` on `libgit2-sys`, `rusqlite` on
`libsqlite3-sys`.

### 6. Licensing

The Rust code goes from `Apache-2.0 OR MIT` to Apache-2.0 only, matching
upstream, starting with 0.5.0 / 4.0.0 from this repo. Narrowing the grant needs nothing from the three outside
contributors (JaminKoke #29, Nora Papale #44, uttarayan21 #52). Published
versions keep their dual license. The vendored manifold and oneTBB sources
ship with their own license and notice files (section 3). So do the C headers
under `wasm32-uu/libc-include/`, which are trimmed from musl (MIT,
`wasm32-uu/LICENSES/LICENSE-musl`), and the files adapted from libc++
(Apache-2.0 WITH LLVM-exception, `wasm32-uu/LICENSES/LICENSE-llvm`).

### 7. History

One import commit adds `bindings/rust/` and links back to this repo, which
stays readable (archived) for blame. A subtree merge would bring hundreds of
downstream commits into upstream's history.

### 8. CI

Rust is an official binding, so it is gated like Python and WASM, which
upstream builds and tests on every PR with no path filter.

- Rust build and test on Linux runs on every PR and is required.
- The ABI check runs on every PR and is required. A changed C signature breaks
  Rust the way a C++ change breaks the Python build.
- The coverage check (every C function has a Rust declaration) runs on every
  PR but is advisory. Python does not need a binding for every new C++
  function either. The release staging check makes it blocking before a
  publish.
- The packaging check (PR mode of the staging tool) runs on every PR that
  touches a packaged path, `src/` included, since `src/` ships in the `.crate`.
  It is its own job and required whenever it runs, so a `src/` change that
  breaks the package blocks without pulling in the whole matrix.
- The full set runs when a PR touches `bindings/rust/`, `bindings/c/`,
  `bindings/CMakeLists.txt`, `include/`, the root `CMakeLists.txt`, `cmake/`
  or the Rust workflow, and is
  required when it runs. It is every lane we run today: Format, Deny, macOS,
  Windows, Linux without TBB, MSRV, semver, clippy and docs, both wasm targets,
  Nix offline, the packaging check, and the sanitizer. `src/` changes rely on
  the always-on jobs plus upstream's own C++ matrix.
- GitHub treats a required check whose workflow a `paths:` filter skipped as
  never reported, which blocks the merge. So the full set hangs off one
  required gate job that runs with `always()`. A change-detector job outputs
  `full_required` and `package_required` from one committed trigger
  manifest with a list for each. The package list is the staging tool's
  packaged-path list, read from the same file so the two cannot drift. The
  full list adds what is not packaged, like the Rust workflow. Tests feed the
  detector a change under each listed path (`src/`, `bindings/CMakeLists.txt`,
  Rust sources, C headers, the root CMake files, the workflow), and any
  detector error fails closed. The gate fails unless the
  detector succeeded, and requires success from the exact list of jobs each
  true output calls for. It passes when both are false. The Rust workflow also
  runs on `merge_group`, but upstream's other required workflows do not, so a
  merge queue would need them all changed. That is upstream's call.
- Every CI selector, cache key, `-p` argument and cbindgen crate name moves to
  the real crates, not the facades.

### 9. Publishing and ownership

- Until the cutover, releases publish from this repo with the `publish` skill,
  as today. After it, only upstream publishes 4.x, and its first version of
  each crate must be above the last one published here.
- Before the cutover release, freeze 4.x releases here: check that every
  release finished, record each crate's last version and checksum, check
  ownership and the trusted-publisher entries, and make 4.x unpublishable
  here (`publish = false` on `main`, which the guard then requires). The
  freeze also proves no fix released here is missing upstream:
  - Every 4.x release here has a recorded mapping: its commit here, the
    paired commit on upstream master, and the commit on the cutover release
    branch. The freeze fails on any release without all three, or whose
    release-branch commit is not an ancestor of the cutover tag
    (`git merge-base --is-ancestor`).
  - A committed comparison manifest lists the files shared by both trees
    (source and tests), the expected path and name changes, and the files
    that exist on only one side because of the move (`build.rs` source
    selection, packaging, downstream-only machinery). Shared files must match
    after those changes. A one-sided file has no counterpart to compare,
    so each released change that touched one is classified in the manifest
    instead: ported, with the upstream commit and the test that covers it,
    or dropped on purpose, with the reason. The freeze fails on any released
    change left unclassified.
  - It runs against the cutover tag after the tag is pushed and before the
    GitHub Release is published. Upstream's other publishers, npm among
    them, also start on the published release, so a problem found after
    that point is too late. Upstream's prepare-release instructions already
    make tagging and publishing the release two steps. The freeze record,
    committed here, holds the tag's commit SHA. The `crates-io` environment
    reviewer (section 9) checks the workflow's tag SHA against it before
    approving the upload.
- One workflow, `.github/workflows/rust-publish.yml`, with crates.io trusted
  publishing (no stored token). It has two release units, each resumable, and
  it skips versions that are already published:
  - sys: `manifold3d-sys`, wait for the index, then `manifold-csg-sys`
  - safe: `manifold3d`, wait, then `manifold-csg`
- Resuming never trusts a version just because it exists: for an
  already-published version, the workflow downloads it and requires its
  checksum and recorded commits to match the staged artifact, and aborts on
  any mismatch, before publishing anything that pins it. A no-upload mode
  tests that path against a synthetic version, since a real version published
  from here was built differently and can never match.
- Triggers: an upstream GitHub release runs the sys unit at the new upstream
  version, and the safe unit when its version changed. The safe unit starts
  only after the sys unit has finished and its versions show in the index. Manual dispatch runs
  either unit for Rust-only releases. A sys fix takes an exact upstream tag
  and vendors that, never master. A safe-only release is verified against the
  published `-sys` from crates.io, not the path dependency.
- Exact-pinned facades cannot be dry-run before their canonical version is on
  crates.io, so the facade step of each unit runs its checks after the
  canonical publish.
- zmerlynn is maintainer of record. elalish becomes a co-owner of all four
  crate names, so someone upstream can publish or yank if needed.
- Trusted publishing makes the upstream repo's workflow the publisher. So each
  of the four crates needs its own trusted-publisher entry, and the workflow
  runs in a protected `crates-io` environment with zmerlynn as required
  reviewer, with only `contents: read` and `id-token: write`. Those are
  upstream-side settings, so they are questions for upstream below.

### 10. What moves besides the crates

| Today | After the move |
|---|---|
| playground | built by upstream's existing deploy workflow into a fixed subdirectory of `gh-pages`. No second Pages publisher. |
| wasm32-unknown-unknown support and lane | moves, with `wasm32-uu/` and `src/wasm_uu_rt.rs` inside `-sys`. No outside runtime is vendored or fetched. |
| migration guides | upstream's `docs/migrating.md` gets a Rust section that links to or absorbs them |
| prebuilt-library hatch and nix-offline lane | renamed `MANIFOLD3D_LIB_DIR`, folded into upstream's `flake.nix` |
| `check-abi.py`, `check-api-coverage.py`, the ABI self-test | move, reading the local header instead of fetching it |
| `pins.py` | the parts `check-abi.py` still needs move. The manifold pin itself goes away. |
| `upstream-watch`, `flake-lock`, `next-sync`, `next-upstream`, `check-upstream.py`, the publish guard's next mode | dropped |
| `.claude/` skills | `publish`, `deep-review` and `pr` move, rewritten for `bindings/rust/`. `update-upstream` and `review-batch` don't. |
| `.cargo/config.toml` | moves, and gains the in-tree source dir (section 2) |
| `deny.toml`, sanitizer suppressions | move with their lanes |
| root `README.md`, `TODO.md`, `API_COVERAGE.md` | README becomes `bindings/rust/README.md`, rewritten for `manifold3d`. `API_COVERAGE.md` moves. `TODO.md` is emptied into issues. |
| `LICENSE-APACHE`, `LICENSE-MIT` | the crates point at upstream's `LICENSE`. The MIT files go. |
| `.gitignore`, `.gitattributes` | the Rust entries merge into upstream's (`*.patch eol=lf` only if carry-patches come back) |
| `flake.nix`, `flake.lock` | folded into upstream's flake (see the hatch row) |

An earlier version of this plan also moved `wasm-cxx-shim` into upstream
(elalish/manifold#2239). That is no longer needed, since the Rust build no
longer uses the shim, and the PR is expected to close. The standalone
zmerlynn/wasm-cxx-shim repo stays for C and C++ users.

### 11. This repo afterwards

The README points to the new home. Issues move or close. The `3.5` branch
keeps 3.5.x patches only as long as needed. The repo is archived after the
first upstream Rust release has shipped all four crates and the publish and
recovery paths have worked once, not just because 4.0 was tagged. Existing crate versions stay downloadable.

## Phases

Phases 0 to 2 are done.

0. **Before the rename.**
   - On `main`: make `next-upstream.yml` and the "ABI check against next" step
     path-agnostic (`pins.py` prints the sys crate path), so phase 1 does not
     break them.
   - On `next`: the review findings that do not depend on the move. That means
     stale docs (`docs/next-branch.md`, `TODO.md`, the wasm-uu plan, the README
     precision note), the silent upstream changes missing from the CHANGELOG
     and guide, and the missing tests. Drop the 3.x leftovers in 0.5.0:
     `Rect2`, `CrossSection::bounds_rect2` and `MeshGL{,64}::new_with_tangents`.
     Rename `CrossSection::simplify`'s parameter to `tolerance`.
1. **On `next`.** Make `manifold3d` / `manifold3d-sys` the real crates and the
   `manifold-csg` names facades. Rename the env vars, with the hard error for
   old names. Relicense to Apache-2.0. Take `manifold3d-macros` out of the next
   workspace. Switch `-sys` to the `100 * upstream_patch + n` numbering.
   Rewrite the publish skill's order for the new canonical crates:
   `manifold3d-sys`, `manifold-csg-sys`, `manifold3d`, `manifold-csg`.
   **On `main`.** Teach the publish guard and the publish skill the per-branch
   rules (section 1), with the old order on `3.5`, and run CI on `3.5` pushes
   and PRs. Set `manifold3d-macros` to `publish = false` on `main`, so the
   branch cut from it already passes the `3.5` rule that only the four
   crates publish.
2. **Upstream tags 4.0.** Cut a protected `3.5` branch from `main`. `next`
   pins `v4.0.0` and merges into `main`. Publish
   `manifold3d-sys` 4.0.0 and `manifold3d` 0.5.0, then the facades, from here.
3. **In a fork branch of `elalish/manifold`.** Import the tree as
   `bindings/rust/`. Add the in-tree source dir, the staging tool, the CI jobs
   and gate, the publish workflow and the playground build. Drop the
   downstream-only machinery. Prove the staging tool in release mode against
   `v4.0.0` without publishing, and the publish workflow in its no-upload
   mode. Carry over fixes from here as they land, and rebase on master.
4. **Merge upstream.** The upstream PR merges. 4.x fixes still land here
   first and publish from here until the next step.
5. **Cutover.** Upstream merges its release-prep PR on a release branch
   that has every paired fix, and pushes the tag. Freeze 4.x releases here
   against that tag (section 9). Then upstream publishes the GitHub Release,
   and the publish workflow publishes all four crates once the environment
   reviewer has checked the tag SHA against the freeze record. From then on 4.x
   fixes land upstream only.
6. **Here, afterwards.** See section 11.

## What users see at each step

| Step | Effect on published users |
|---|---|
| Phases 0-1 | None for crates.io users. Git users of `next` break on the renames. |
| 4.0 release from here | `"0.4"` and `"3"` requirements stay on the old line. Moving to 0.5 / 4.0 is opt-in and brings the API, name and env var changes. Raw `-sys` users who write `"4.0.0"` get any 4.x, so the docs ask for `~4.0`. Emscripten users of a facade must add `manifold3d-sys` directly to read `DEP_MANIFOLD_LINK_ARGS`. A graph that mixes 3.5 and 4.0 sys crates fails to resolve, because both keep `links = "manifold"`. |
| First upstream release (the cutover) | All four crates get a new version. No API change from the move itself. `-sys` builds offline by default. The crates' repository link points at upstream. |
| Archive | Old releases stay downloadable. 3.5 maintenance and issue support end. |

## Questions for upstream

Blockers, roughly in order of how much of the plan depends on the answer:

1. Will 4.x minors change the C API additively only, with removals and
   signature changes waiting for 5.0? 3.4 and 3.5 both broke it. We can run
   the ABI checker against the latest 4.x tag so a break shows up on the PR.
   With that promise, `manifold3d` takes any 4.x `-sys` and releases only when
   it wants to. Without it, every upstream minor forces a Rust release.
2. Rust is an official binding, so we'd gate it like Python and WASM (section
   8): build and test plus the ABI check required on every PR, and the full
   set required on C API, `include/` and CMake changes. Please make those
   required checks. Are the CI minutes a concern? And when a contributor's C
   API change breaks Rust while zmerlynn is away, who may bypass?
3. Should binding-only fixes number the same way across bindings? Rust
   `-sys` maps upstream 4.0.1 to 4.0.100, leaving 4.0.1 to 4.0.99 for fixes to
   the raw bindings on the 4.0.0 tree. PyPI and npm match upstream exactly
   today, so a binding-only fix there has no number of its own. Python's native
   answer would be a post-release (`4.0.0.post1`), npm has none. Would you
   want one scheme everywhere, or each binding in its own ecosystem's style?
4. Access and ownership: what role will zmerlynn have (enough to dispatch the
   publish workflow and fix CI, at least)? Will you set up a protected
   `crates-io` environment, co-own the four crate names, and accept a
   CODEOWNERS entry routing `bindings/rust/` to zmerlynn? After this repo is
   archived, who handles Rust security fixes, emergency yanks and RustSec
   advisories, and how are they announced?

Assumptions. Tell us if any is wrong:

- The `-sys` crate bundles source on crates.io so builds need no network:
  manifold and oneTBB at the tag your CMake pins, with their license and
  notice files. wasm32-unknown-unknown needs nothing more: its small C and
  C++ runtime (headers trimmed from musl, plus libc++ glue) is part of the
  `-sys` crate.
- Rust 4.0 ships from the bindings repo when you tag 4.0, and the move
  follows. Your 4.0 notes can point at it.

- Prepare-release also sets the Rust versions and runs the Rust staging check
  in PR mode before tagging. Today it takes one version and
  `scripts/set_version.py` writes it everywhere, so it would gain a derived
  `-sys` version (upstream 4.0.1 gives 4.0.100), an optional safe-crate
  version, and a check that both are above what crates.io has.
- Your release tags never move once pushed. The staging tool refuses a tag
  whose commit changed, including oneTBB's.
- Rust publishes for final releases only. Upstream has not cut a pre-release
  so far.
- No merge queue today. The Rust gate handles `merge_group`, but your other
  required workflows would need it too before you turn one on.

To settle in review, since they are cheap to change later:

- How Rust-only releases show up on the GitHub Releases page, if at all.
- The `gh-pages` subdirectory for the playground.
- Whether any `.claude/` agent files belong in-tree, or contributor docs are
  the interface.
