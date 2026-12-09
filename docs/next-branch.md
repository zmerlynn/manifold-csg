# The `next` branch

`next` carries the port to upstream manifold 4.0 while `main` keeps shipping 3.5.x patch releases. It pins upstream's `v4.0.0` tag. Nothing is published from it. This doc is how it is maintained. When the port merges to `main`, the exit steps at the end remove `next` and this doc. The move of the bindings into elalish/manifold, which follows the 4.0 release, is planned in [`docs/plans/upstream-move.md`](https://github.com/zmerlynn/manifold-csg/blob/main/docs/plans/upstream-move.md) (on `main`).

## Why a branch

Upstream master breaks most of our surface:

- the C API no longer takes caller-allocated memory, so every `manifold_alloc_*` / `_size` / `_destruct_*` function is gone
- 48 functions were removed and 8 added
- tolerance became relative precision
- Clipper2 is no longer a dependency

That's too much to land on `main` piece by piece without blocking 3.5.x releases. On `next` it can go in small PRs, each with CI.

## Rules for `next`

- **`next` was created directly at its first commit**, which pins upstream master, sets the `-dev` versions and adds `publish = false`. Creating it at `main`'s tip would fail the publish guard on its first push.

- **PRs only.** A ruleset protects `next` against deletion and force-push, and requires PRs with the required checks below. It doesn't require linear history, so sync PRs can be merged with a merge commit. Strict up-to-date is off.
- **Merge commits are allowed in the repo for `next`'s sake.** The `main` ruleset still allows only squash and rebase, so `main` stays linear. Port PRs into `next` can be squashed. Sync PRs from `main` must be merged with a merge commit (see "Syncing with main").
- **The pin is upstream's `v4.0.0` tag.** It moved forward by master SHA until the tag. Any further move goes in its own PR into `next`. The weekly upstream build (below) still builds `next` against master.
- **Versions are `0.5.0-dev` (workspace) and `3.99.100-dev` (sys crates).** At the exit the sys crates take upstream's version, `4.0.0` for upstream 4.0.0, as in section 5 of the upstream-move plan.

## Publish guard

Nothing should be publishable from `next` by accident. A `-dev` version doesn't stop it, because crates.io accepts pre-release versions.

- Every published crate on `next` has `publish = false`, so `cargo publish` refuses however it is run. That covers `manifold-csg`, `manifold-csg-sys`, `manifold3d` and `manifold3d-sys`. `manifold3d-macros` is deprecated: it has `publish = false` on `main` and `3.5` and is removed from `next`, and the guard accepts either.
- `scripts/check-publish-guard.py` runs in the Format job, which is required on every branch it checks. It takes the branch from the PR's base or the pushed branch.
  - On `next`, it requires `publish = false` on the four crates.
  - On `main` and `3.5`, it forbids `publish = false` on them and pre-release versions. So the final `next` -> `main` merge can't bring the guard along and quietly block the release.
  - On `3.5`, the sys pair must also be 3.5.x and the safe pair 0.4.x. `3.5` is cut from `main` when 4.0 merges there, and keeps publishing 3.5.x until the repo is archived (see the [upstream-move plan](plans/upstream-move.md)).
  - On every branch, a facade's dependency on its canonical crate must be an exact `=<version>` pin. The safe crate's dependency on the sys crate must be `~<version>` or `=<version>`, and a bare `<version>` is allowed only on the 3.x line. A facade's own version must equal its canonical's. Those three are the only edges between the four, each once and in `[dependencies]`: any other, in any table including target-specific ones, fails. `scripts/test-publish-guard.py` proves these rules by mutation.
- The publish skill refuses to run from any branch but `main` or `3.5`.

## CI lanes on `next`

`ci.yml` runs on PRs into `next` and on pushes to it. Semver skips itself while the workspace version is a pre-release, which keys on the tree, not the branch name, so PRs stacked on `next` skip it too. nix-offline runs on `next` now that the pin is a release tag.

| Lane | On `next` |
|---|---|
| Format, Docs, Deny, MSRV | required from the start |
| Linux, Linux (no TBB), macOS, Windows, Emscripten (wasm32), API coverage | required since the C API port (#71-#74) finished. Before that the test binaries referenced removed symbols and could not link. |
| Wasm32 (unknown-unknown) | required since the wasm-uu catch-up (#77, wasm-cxx-shim v0.6.0). |
| Nix (offline / prebuilt manifold) | skips itself off `main` while the pin isn't a release tag, because `flake.nix` fetches `pinnedSrc` by tag. It runs again once `next` pins a 4.0 tag. On `main` a SHA pin still fails it. |
| Semver | skips itself whenever the workspace version is a pre-release, as it is on `next`. Every port PR is breaking on purpose, and it compares against 0.4.x on crates.io. The publish guard keeps pre-release versions off `main`, so it always runs there. |
| API coverage | runs. It fetches `manifoldc.h` at the pinned ref, so a SHA works. |

## Weekly workflows

Both live on `main`, because GitHub runs schedules only from the default branch. Both run on Mondays and can be started with `workflow_dispatch`.

### Next sync (`next-sync.yml`, 15:00 UTC)

When `main` has commits that `next` lacks and no sync PR is open, this opens "Merge main into next", with head `main` and base `next`. The head is `main` itself, so an open PR always carries the latest `main` and the workflow never pushes.

- **Merge it with a merge commit.** Squash or rebase would copy `main`'s commits instead of making them ancestors, so every later sync would bring them again and conflict with itself.
- **On a conflict**, make a branch from `next`, `git merge origin/main`, resolve, open that as the sync PR (merge-commit it too), and close the bot's.
- **Closing it by hand** defers it until `main` moves.
- It uses the `FLAKE_LOCK_TOKEN` secret (see `flake-lock.yml`). The PRs show up as yours, so GitHub doesn't email you about them. Look for them on Mondays.

### Next vs upstream master (`next-upstream.yml`, 15:30 UTC)

This checks out `next` and points `MANIFOLD_VERSION` at upstream master's HEAD, without committing anything. It then builds the sys crate, runs `check-api-coverage.py` (which names any C function added or removed since the pin), and runs `cargo test`. The step summary lists the upstream commits between `next`'s pin and master. A red run is the notification.

Check the summary for which step failed. A failed step at master, when the same step passes on `next` itself, is a new upstream break.

## Moving the pin

1. Read the latest "Next vs upstream master" summary for what the move brings.
2. In a PR into `next`, set `MANIFOLD_VERSION` to the new master SHA. Keep the line's exact shape, because `scripts/pins.py` parses it.
3. Fix what breaks in the same PR if it's small. Otherwise land the pin move with the fix as the next PR.

## Port order

Each step is one or more PRs into `next`, and each leaves the branch building.

1. **C API port (done, #71-#74).** The sys declarations and the safe crate's memory model could not land separately, because each signature change breaks its callers. So they went in one module at a time, each PR regenerating its sys declarations from the pinned header together with the safe callers:
   - #71: BoundingBox, Rect, triangulation, ExecutionContext, ray casting, plus the `owned()` helper.
   - #72: MeshGL and MeshGL64, plus `copy_out()` for borrowed data getters.
   - #73: CrossSection and the polygon helpers. `FillRule::Negative` and `CrossSection::compose` went with upstream.
   - #74: Manifold. The removed smoothing and tolerance APIs went, `as_original` took an `id`, and `winding_number`, relative precision and `manifold_version` arrived. Tests linked again and all passed.

   The safe API breaks the plan had as a separate step landed with their modules, along with `MIGRATION_0.4.2_TO_0.5.0.md`. The tests turned up two upstream behavior changes, and both are in the CHANGELOG: primitives start with original ID 0, and `Manifold::compose` became a union (upstream later removed it).
2. **Test drift.** Re-check after each pin move. So far:
   - The move to master `2cac6b03` (upstream's C API cleanup for 4.0) brought API changes rather than drift: per-call `CircularQuality` replaced the global circular setters, normals always go in MeshGL channels 3-5 (the old index counted from after position), `RayHit` reports original and face IDs, the MeshGL options structs gained `struct_size`, and `Manifold::compose` went. The wasm-uu lane needed wasm-cxx-shim v0.8.0, which adds `abort` (upstream's `Vec` now aborts on a failed allocation), `nextafter`, and a `stderr`/`fprintf` that drop their output. A segment count passed to a partial `revolve` changed meaning, from divisions across the arc to a full-circle count. The CHANGELOG and migration guide cover them.
   - The move to master `f2ac962f` brought per-Manifold relative precision (`with_precision` / `precision` replace the process-global setter, and built shapes and `MeshGL` input get float precision while `MeshGL64` input keeps `1e-12`), `remove_degenerates`, batch warps for Manifold and CrossSection, and upstream's error text in `CsgError`. Empty profiles now extrude, revolve and trim to an empty manifold with no error. No existing test needed a new expected number. The CHANGELOG and migration guide cover the behavioral changes.
   - The move to `v4.0.0` brought `CrossSection::winding_number`, made `warp` drop smoothing tangents and capped input face IDs at `i32::MAX`.
   - Update expected numbers that change because of upstream kernel changes (boolean tie-breaking, degenerate removal).
   - Note each one in the CHANGELOG's unreleased section and the migration guide. They compile cleanly but change output.
3. **wasm-uu catch-up (done, #77).** wasm-cxx-shim v0.6.0 tested the `next` pin of the time. v0.8.0 now builds the current pin. Building manifold master against the shim needed `frexp`/`fmod` in its libm, a fake advancing `steady_clock::now()`, `__throw_system_error` and an adapted `std::pmr` pool in the reference `libcxx-extras.cpp`, and a `<mutex>` stub that reuses libc++'s own lock types; both repos dropped Clipper2 from the wasm build. Codex adversarial reviews of the shim change and of `main...next` found real issues, fixed in the shim PR and in #76.
   - The fake clock is gone. elalish/manifold#1963 stopped manifold naming `std::chrono::steady_clock` in default builds, shim v0.7.0 dropped the clock, and `_LIBCPP_HAS_MONOTONIC_CLOCK` is off again in our `wasm32-uu/` copy.
   - The vendored `wasm32-uu/` files are copies of the shim's `test/manifold-link/` references; re-copy them on every `WASM_CXX_SHIM_TAG` bump (see CLAUDE.md "Pin / shim follow-ups").
4. **Docs.** `API_COVERAGE.md` and the CLAUDE.md FFI rules were updated with the C API port. The README is rewritten for the `manifold3d` names in phase 1 of the upstream-move plan.

## Exit

The upstream-move plan ships 4.0 from this repo first, then moves the bindings. Its phases 1 and 2 are the exit:

1. Done: phase 1 landed on `next`. `manifold3d` / `manifold3d-sys` are the real crates and the `manifold-csg` names facades, the env vars are renamed, and the license is Apache-2.0.
2. Done: `next` pins `v4.0.0`, with `pinnedSrc` in `flake.nix` to match, so `nix-offline` runs on `next` again.
3. Tag the tip of `next` as `next-history` so the per-step history survives. A PR into `next` cannot drop `publish = false`, since the guard requires it there. So cut an exit branch from `next-history`, remove `publish = false` and the `-dev` suffixes on it, and open that branch into `main`. The guard fails it on `main` if either is left. Squash it, since `main` allows only squash and rebase. Before the merge, cut a `3.5` branch from `main` in case 3.5.x needs another patch.
4. Release `manifold3d-sys` 4.0.0 and `manifold3d` 0.5.0, then the facades, with the migration guide.
5. Clean up:
   - Delete `next-sync.yml`, `next-upstream.yml`, the `next` handling in `ci.yml` and `check-publish-guard.py`, and this doc with its CLAUDE.md section.
   - Delete the `next` ruleset and the `next` branch.
   - Turn merge commits back off for the repo.
