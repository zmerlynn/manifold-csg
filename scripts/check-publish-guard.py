#!/usr/bin/env python3
"""Check which crates each branch can publish, and at what versions.

The four published crates are `manifold-csg`, `manifold-csg-sys`,
`manifold3d` and `manifold3d-sys`. `manifold3d-macros` is deprecated and
must say `publish = false` everywhere (or be gone).

- `next`: all four must say `publish = false`, so cargo itself refuses
  `cargo publish` there, however it is run. A pre-release version does not
  stop it: crates.io accepts those.
- `main` and `3.5`: none of the four may say `publish = false` and none may
  carry a pre-release suffix. That stops the final `next` -> `main` merge
  from bringing the guard or a `-dev` version along and quietly blocking the
  next release.
- `3.5` also keeps to the 3.5.x line: the sys pair is 3.5.x and the safe
  pair 0.4.x.
- On every branch, each dependency between the four (a facade on its
  canonical crate, the safe crate on its sys crate) must name exactly the
  version of the crate it points at, `=` or not. Otherwise a publish could
  ship a facade pinned to a version that does not exist.

The freeze before the upstream cutover makes the four unpublishable on
`main` again. That PR changes this script too. See
docs/plans/upstream-move.md, section 9.

The branch is the PR's base (GITHUB_BASE_REF) or else the pushed branch
(GITHUB_REF_NAME), or the first argument when run by hand. Any other branch
is not checked. See docs/next-branch.md.

    python3 scripts/check-publish-guard.py next
"""

import os
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CRATES = [
    "manifold-csg",
    "manifold-csg-sys",
    "manifold3d",
    "manifold3d-sys",
]
DEPRECATED = ["manifold3d-macros"]
SYS = {"manifold-csg-sys", "manifold3d-sys"}
# The 3.5 branch's version lines, by crate kind.
LINE_35 = {"sys": "3.5.", "safe": "0.4."}


def load(path):
    with open(path, "rb") as f:
        return tomllib.load(f)


def blocked(package):
    # publish = [] blocks publishing just like false does.
    return package.get("publish", True) in (False, [])


def main():
    if len(sys.argv) > 1:
        branch = sys.argv[1]
    else:
        branch = os.environ.get("GITHUB_BASE_REF") or os.environ.get("GITHUB_REF_NAME", "")
    if branch not in ("main", "next", "3.5"):
        print(f"publish guard: not checked on branch {branch!r}")
        return 0

    workspace_version = load(ROOT / "Cargo.toml")["workspace"]["package"]["version"]
    problems = []
    manifests = {}
    versions = {}
    for name in CRATES:
        manifest = load(ROOT / "crates" / name / "Cargo.toml")
        version = manifest["package"]["version"]
        if isinstance(version, dict):  # version.workspace = true
            version = workspace_version
        manifests[name] = manifest
        versions[name] = version

    for name in CRATES:
        package = manifests[name]["package"]
        version = versions[name]
        if branch == "next":
            if not blocked(package):
                problems.append(f"{name}: needs `publish = false` on next")
            continue
        if blocked(package):
            problems.append(f"{name}: `publish = false` must not reach {branch}")
        if "-" in version:
            problems.append(f"{name}: pre-release version {version} must not reach {branch}")
        if branch == "3.5":
            line = LINE_35["sys" if name in SYS else "safe"]
            if not version.startswith(line):
                problems.append(f"{name}: {version} is not on the {line}x line that 3.5 publishes")

    for name in CRATES:
        for dep, spec in manifests[name].get("dependencies", {}).items():
            if dep not in versions or not isinstance(spec, dict):
                continue
            req = spec.get("version")
            if req is None or req.removeprefix("=") != versions[dep]:
                problems.append(
                    f"{name}: depends on {dep} {req!r}, but {dep} is {versions[dep]}"
                )

    for name in DEPRECATED:
        path = ROOT / "crates" / name / "Cargo.toml"
        if path.exists() and not blocked(load(path)["package"]):
            problems.append(f"{name}: deprecated, needs `publish = false`")

    for p in problems:
        print(f"::error::{p}")
    if problems:
        print("See docs/next-branch.md, 'Publish guard'.")
        return 1
    print(f"publish guard: ok for {branch} ({len(CRATES)} crates)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
