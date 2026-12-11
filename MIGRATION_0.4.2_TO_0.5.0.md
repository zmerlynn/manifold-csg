# Migrating from manifold-csg 0.4.2 to manifold3d 0.5.0

0.5.0 wraps upstream manifold 4.0.0.

Upstream's 4.0 work changes the C API under this crate (handles are no longer
caller-allocated) and removes a few features outright. Most of that stays
inside the crate. What reaches your code is listed below: some removed
methods, a few changed signatures, and several changes in behavior that
compile cleanly (marked **Behavioral**), so read those even if your build
passes.

## Cargo.toml

The code now lives in `manifold3d` and `manifold3d-sys`, the names matching
upstream's PyPI package. `manifold-csg` and `manifold-csg-sys` keep shipping
as facades that re-export them at the same versions, so either name works:

```diff
 [dependencies]
-manifold-csg = "0.4"
+manifold3d = "0.5"
```

and rename the paths, `manifold_csg::` to `manifold3d::`. Or keep the old
name and change only the version:

```diff
-manifold-csg = "0.4"
+manifold-csg = "0.5"
```

0.4.x and 0.5.0 cannot share one dependency graph. Both sys lines declare
`links = "manifold"`, so Cargo refuses to resolve a graph with
`manifold-csg-sys` 3.5.x and `manifold3d-sys` 4.0.x in it. If one of your
dependencies uses this crate too, it has to move to 0.5 with you. Before
you change any version, `cargo tree -i manifold-csg-sys@3.5` lists everything
that pulls in 0.4.x. Once the graph fails to resolve, `cargo tree` cannot run,
so put the 0.4 requirement back to use it.

The sys crate moves from 3.5.x to 4.0.x. If you depend on it directly, prefer
`manifold3d-sys = "~4.0"`: upstream minor releases can break the C API, and
Cargo would treat 4.1 as compatible with 4.0.

If you build for emscripten and read `DEP_MANIFOLD_LINK_ARGS` in your build
script, depend on `manifold3d-sys` directly. Cargo sets that variable only for
direct dependents of the crate with `links = "manifold"`, and the
`manifold-csg-sys` facade has none.

## Build env vars are renamed

| Before | Now |
|---|---|
| `MANIFOLD_CSG_LIB_DIR` | `MANIFOLD3D_LIB_DIR` |
| `MANIFOLD_CSG_LIB_KIND` | `MANIFOLD3D_LIB_KIND` |
| `MANIFOLD_CSG_NO_SCCACHE` | `MANIFOLD3D_NO_SCCACHE` |

There is no fallback. If an old name is still set (in a Nix shell, a CI
config or `.cargo/config.toml`), the build fails and names the new one.

## `as_original` takes an ID

```diff
-let m = part.as_original();
+let m = part.as_original(-1);
```

`-1` (any negative value) keeps the old behavior: a new unique ID. `0` matches
all default-constructed manifolds, which skips tracking the joints between
inputs.

## Behavioral: primitives start with original ID 0

`cube`, `sphere`, `cylinder` and the other primitives used to get a unique
original ID each. They now all start at 0, so after a boolean their faces
share one run and coplanar faces can merge across inputs. If you read runs
back out of a `MeshGL` (`num_run`, `run_original_id`, `backside`), mark each
input as an original first:

```diff
-let m = cube.difference(&sphere).to_meshgl64();
+let m = cube.as_original(-1).difference(&sphere.as_original(-1)).to_meshgl64();
```

## `Manifold::compose` is gone

Upstream first made `Compose` a union and then removed it. Use `batch_union`,
which gives the same result for disjoint inputs and merges overlapping ones:

```diff
-let both = Manifold::compose(&[a, b]);
+let both = Manifold::batch_union(&[a, b]);
```

## Circular quality is per call

The global setters are gone: `set_circular_segments`, `set_min_circular_angle`,
`set_min_circular_edge_length`, `reset_to_circular_defaults` and
`get_circular_segments`. Instead, `Manifold::sphere`, `cylinder`, `revolve`,
`CrossSection::circle` and `offset` take a `CircularQuality`, or a plain segment
count as before. Calls that pass a count compile unchanged, and except for a
partial `revolve` (below) they mean what they did:

```rust
let a = Manifold::sphere(1.0, 32); // 32 segments, as before
let b = Manifold::sphere(1.0, 0); // default quality, as before
```

Code that changed the globals passes the quality to each call instead:

```diff
-manifold_csg::set_min_circular_edge_length(0.1);
-let s = Manifold::sphere(1.0, 0);
+let fine = CircularQuality { min_edge_length: 0.1, ..Default::default() };
+let s = Manifold::sphere(1.0, fine);
```

```diff
-let n = manifold_csg::get_circular_segments(r);
+let n = CircularQuality::default().segments_for(r);
```

`segments: 0` means the default quality, as `0` did before, but it no longer
reads any global state, so a quality setting from elsewhere in the process
cannot change your geometry.

**Behavioral:** a sphere's segment count rounds up to a multiple of 4. A count
set with `set_circular_segments` used to round down for spheres, so
`set_circular_segments(10)` gave 8 segments, while `Manifold::sphere(r, 10)`
gives 12. Pass the lower multiple of 4 to keep the old sphere.

## Behavioral: partial `revolve` counts per full circle

A segment count passed to `revolve` used to be the number of divisions across
the swept angle. It is now the count for a full circle, and a partial sweep
gets the matching fraction, rounded up. So `revolve(&cs, 16, 90.0)` used to
build 16 divisions and now builds 4. Use `CircularQuality::for_divisions` to
ask for a number of divisions across the arc:

```diff
-let m = Manifold::revolve(&cs, 16, 90.0);
+let m = Manifold::revolve(&cs, CircularQuality::for_divisions(16, 90.0), 90.0);
```

Every full circle has at least 3 segments, so a sweep over 120 degrees gets
at least 2 divisions and one over 240 degrees at least 3. A partial revolve at
the default quality also changed slightly: its division count is now rounded
up instead of down. A full 360-degree revolve is unchanged.

## Behavioral: normals live in channels 3-5

`calculate_normals` and `smooth_by_normals` no longer take a property index.
Upstream always puts normals in MeshGL property channels 3-5, right after
position:

```diff
-let m = m.calculate_normals(3, 60.0).smooth_by_normals(3);
+let m = m.calculate_normals(60.0).smooth_by_normals();
```

The old index counted properties after position, so `calculate_normals(3, ..)`
put normals in MeshGL channels 6-8 (and `num_prop()` became 6). They are now in
channels 3-5 (and `num_prop()` is 3). Code that reads normals out of
`vert_properties` at a fixed offset, or that stored other data in channels 3-5,
has to change. An old index of 0 gives the same layout as before.

`to_meshgl_with_normals`, `to_meshgl64_with_normals`, `to_mesh_f32_with_normals`
and `to_mesh_f64_with_normals` are gone. Call `calculate_normals` and then the
plain getter, which now returns the normals in world space after transforms
and booleans:

```diff
-let (verts, n_props, tris) = m.to_mesh_f64_with_normals(3);
+let (verts, n_props, tris) = m.calculate_normals(60.0).to_mesh_f64();
```

That rewrite recomputes the normals. If the mesh brought its own normals in
channels 3-5, keep them by marking the runs as normals when you build the mesh
instead: set bit 1 in `run_flags` on `MeshGL64Options` (or `MeshGLOptions`),
one byte per run. Upstream then rotates them along with transforms. Without the
flag, imported normals are carried through as plain properties, so a rotation
leaves them pointing the old way.


## Behavioral: `simplify` keeps different vertices

`Manifold::simplify` uses upstream's new decimation. Surfaces still move by
less than the tolerance, but the same tolerance keeps a different subset of
vertices, usually fewer. Re-check tests that pin vertex or triangle counts
after `simplify`.

## Behavioral: `revolve` angle rules

`Manifold::revolve` now:

- treats a zero or non-finite `revolve_degrees` as invalid input, so
  `status()` returns an error (it used to return an empty manifold);
- revolves the other way for a negative angle (it used to give an empty
  result);
- builds a solid for small angles that used to give an empty result.

## Smoothing constructors are gone

Upstream removed the mesh-plus-sharpened-edges `Smooth` constructors and
`SmoothOut`, so these are gone: `Manifold::smooth_f32`, `smooth_f64`,
`smooth_f64_with_context` and `smooth_out`. Upstream's replacements:

- `smooth_by_normals()` for smoothing driven by vertex normals
  (compute them with `calculate_normals` first if the mesh has none).
- Halfedge tangents supplied directly, through `MeshGL64::new_with_options`
  with `MeshGL64Options::new().halfedge_tangents(..)`, then `refine`.

## Per-manifold tolerance is gone

`Manifold::set_tolerance` and `get_tolerance` are gone. Upstream replaced them
with a relative precision that each manifold carries:

```diff
-let m = m.set_tolerance(1e-6);
+let m = m.with_precision(1e-6 / scale); // scale: largest |bounding box coordinate|
-let t = m.get_tolerance();
+let t = m.epsilon(); // precision() times the bounding box scale
```

A boolean uses the smallest precision of its inputs, where 3.x used the largest
tolerance. So for later booleans to merge within `t`, call `with_precision` on
every input, not just one.

`with_precision` affects later operations on that manifold, and `precision()`
reads it back. Values below `Manifold::MIN_RELATIVE_PRECISION` (`1e-12`) are
raised to it, and `0.0`, negative or non-finite values give `f32::EPSILON`. To
remove detail now, rather than merge more in later operations, use
`simplify(t)`.

**Behavioral:** the default depends on where the manifold came from. A manifold
built from a `MeshGL64` (including `from_mesh_f64`) gets `1e-12`, the same as
3.x's default. One built from a `MeshGL` (`from_mesh_f32`) and every built shape
(`cube`, `sphere`, `cylinder`, `extrude`, `revolve`, `hull_pts`, ...) get
`f32::EPSILON`, about `1.2e-7`. A boolean uses the smallest precision of its
non-empty inputs (an empty boolean result uses the smallest of all of them),
and other operations keep their input's. So a boolean with
one `from_mesh_f64` input stays at double precision, but booleans of primitives
alone treat faces within float precision as coplanar and can give fewer
triangles. Call `.with_precision(Manifold::MIN_RELATIVE_PRECISION)` on one input
to keep the 3.x result.

`MeshGL::tolerance` and `MeshGL64::tolerance` are gone too: a mesh no longer
carries a tolerance. `merge` takes it instead:

```diff
-let merged = mesh.merge();
+let merged = mesh.merge(0.0); // 0.0 = the bounding-box baseline, as before
```

A larger value welds open-edge vertices up to that far apart.

## Behavioral: empty profiles give empty results

`Manifold::extrude` and `revolve` of an empty cross-section (or one whose
contours are all too short, or for `revolve` all at negative X), and
`trim_by_plane` of an empty manifold, give an empty manifold with no error.
They used to give `InvalidConstruction` or `NonFiniteVertex`. Check
`is_empty()` instead of the status. A zero height or angle is still
`InvalidConstruction`.

## Behavioral: mesh constructors keep degenerate triangles

`from_mesh_f64`, `from_meshgl64` and the f32 forms no longer remove degenerate
triangles or collapse redundant coplanar vertices. Call `remove_degenerates()`
on the result to clean them as 0.4 did.

## Behavioral: invalid parameters that used to be clamped are errors

These give `InvalidConstruction` now (check `status()`):

- a negative `scale_x` or `scale_y` in `extrude_with_options`, which was
  clamped to 0. Clamp it yourself for the old result.
- a zero or non-finite `mirror` normal, which gave an empty manifold.
- a zero or non-finite normal, or a non-finite offset, in `split_by_plane` and
  `trim_by_plane`.

A non-finite point in `hull_pts` now gives `NonFiniteVertex`.

## Behavioral: smaller output changes

- `CrossSection::simplify` re-applies the fill rule when it removes vertices,
  so a coarse simplify no longer leaves self-overlapping contours.
- `CrossSection::simplify` raises every tolerance to a floor that scales with
  the largest absolute coordinate, so `simplify(0.0)` no longer removes
  nothing, and large geometry loses more near-collinear vertices. `1e-6`, the
  3.x default, gives the 3.x result only where the floor is smaller
  (coordinates below about `5e5`).
- `CrossSection` uses manifold's own 2D engine instead of Clipper2. Areas
  match, but vertex order and count can differ.
- `Manifold::decompose` keeps an enclosed void with the shell around it, so a
  hollow solid is one piece. It used to return the void as a separate,
  inside-out manifold.
- `to_obj` writes coordinates in scientific notation with 16 digits after the
  decimal point.
- An `ExecutionContext` reused for a call that evaluates no booleans keeps the
  progress of its last evaluation instead of resetting it.
- Upstream kernel fixes change output for some inputs: `calculate_curvature`,
  `CrossSection::offset` with `Miter` / `Square` joins, `cylinder` with an
  extreme taper, `CrossSection::mirror` with a tiny or huge normal, `hull` on
  near-coplanar points, and `min_gap` at large or small scales.

## Error messages

`CsgError::ManifoldStatus` now prints upstream's text for the code, for example
`manifold3d status NotManifold: Not manifold`. Match the `ManifoldError` value
rather than the text.

## Behavioral: `face_id` is empty unless the input had face IDs

`MeshGL::face_id` / `MeshGL64::face_id` used to be filled from upstream's
coplanar-face calculation when no input carried face IDs. Now they are empty
in that case. Input face IDs still carry through to the output.

Input face IDs must be at most `i32::MAX`, for `MeshGL` and `MeshGL64` alike.
`new_with_options` still accepts larger ones, but `Manifold::from_meshgl*`
then fails with `InvalidConstruction`.

## Behavioral: `warp` drops smoothing

`Manifold::warp` and `warp_batch` now drop smoothing tangents and
recorded-normal run flags, so a later `refine` does not use directions from
the old surface. Property values, including earlier normals, are kept. Call
`calculate_normals` and `smooth_by_normals` after warping to smooth again, or
use `transform` for an affine change that should keep them.

## CrossSection

- `FillRule::Negative` is gone. Reverse each contour and use
  `FillRule::Positive` for the same result:

  ```rust
  let reversed: Vec<Vec<[f64; 2]>> =
      rings.iter().map(|r| r.iter().rev().copied().collect()).collect();
  let cs = CrossSection::from_polygons_with_fill_rule(&reversed, FillRule::Positive);
  ```

  `EvenOdd`, `NonZero` and `Positive` work as before.
- `CrossSection::compose` is gone. Use `CrossSection::batch_union`, which
  gives the same result for disjoint pieces.
- `Rect2` and `CrossSection::bounds_rect2` are gone. Use `bounds()`, which
  returns a `Rect`:

  ```diff
  -let r = cs.bounds_rect2();
  -let (w, h) = (r.max_x - r.min_x, r.max_y - r.min_y);
  +let [w, h] = cs.bounds().dimensions();
  ```
- `simplify`'s parameter is named `tolerance`, as in the C API. Only the name
  changed, but see the 0 case above.

## `new_with_tangents` is gone

`MeshGL::new_with_tangents` and `MeshGL64::new_with_tangents` duplicated
`new_with_options`:

```diff
-let mesh = MeshGL64::new_with_tangents(&verts, n_props, &tris, &tangents)?;
+let options = MeshGL64Options::new().halfedge_tangents(&tangents);
+let mesh = MeshGL64::new_with_options(&verts, n_props, &tris, options)?;
```

## `RayHit`

`RayHit` has new `crossing` (`+1` where the ray enters the solid, `-1` where it
leaves) and `original_id` fields, and is `#[non_exhaustive]`, so a struct
literal no longer compiles. Results only come from `Manifold::ray_cast`, so
this only matters if you built `RayHit` values yourself, for example in tests.

**Behavioral:** `face_id` is now a `u32` holding the input mesh's face ID (as in
`MeshGL64::face_id`), not an internal triangle index, and `original_id` names the
input mesh. Both are 0 for a mesh that was not tracked or had no face IDs, as
for a plain primitive. Code that used `face_id` to index into the result's
triangles has to find the triangle another way.

## New

- `Manifold::winding_number(point)` and `CrossSection::winding_number(x, y)`.
- `Manifold::with_precision`, `precision` and `MIN_RELATIVE_PRECISION` (see
  above).
- `Manifold::remove_degenerates`.
- `Manifold::warp_batch` and `CrossSection::warp_batch`: like `warp`, but the
  closure runs once with every vertex as a `&mut [[f64; 3]]` (or `[f64; 2]`)
  slice it can rewrite in place.
- `CircularQuality` (see above).
- `MeshGLOptions` / `MeshGL64Options` builders `run_transform`, `run_flags` and
  `face_id`.
- `manifold_version()`, the linked library's `[major, minor, patch]`.

## Raw sys changes

If you use `manifold-csg-sys` directly, every function changed shape:

- `manifold_alloc_*`, `manifold_destruct_*` and the `*_size` functions are
  gone. Constructors and operations return a new handle (`T*`) that you free
  with the matching `manifold_delete_*`.
- Inputs are `const`.
- Data getters (`manifold_meshgl_vert_properties` and friends,
  `manifold_triangulation_tri_verts`) return a `const T*` borrowed from the
  object, valid while it lives, instead of copying into your buffer.
- `ManifoldFillRule` is gone. Use the `of_*`, `even_odd_*` and `non_zero_*`
  cross-section constructors.
- `ManifoldRayHit` has new `crossing` and `original_id` fields, and `face_id`
  is a `u32`, which changes its layout.
- `ManifoldMeshGLOptions` / `ManifoldMeshGL64Options` start with a
  `struct_size` field (set it to `size_of` the struct, or upstream aborts) and
  gain `run_transform`, `run_flags` and `face_id`.
- The circular constructors and `manifold_cross_section_offset` take a
  `*const ManifoldCircularQuality` (null for the default) instead of a segment
  count. The global circular setters and `manifold_get_circular_segments` are
  gone. `manifold_circular_quality_segments_for` and
  `manifold_circular_quality_for_divisions` are new.
- `manifold_calculate_normals` and `manifold_smooth_by_normals` lost their
  normal index, and `manifold_get_meshgl_w_normals` /
  `manifold_get_meshgl64_w_normals` and `manifold_compose` are gone.
- `manifold_cross_section_warp_context` is now `manifold_cross_section_warp`.
- `ManifoldIVec3`, `ManifoldVec4` and `ManifoldProperties` are gone.
- `manifold_meshgl_merge` / `manifold_meshgl64_merge` take a `tolerance`, and
  `manifold_meshgl_tolerance` / `manifold_meshgl64_tolerance` are gone.
- `manifold_manifold_vec_get`, `manifold_cross_section_vec_get` and
  `manifold_polygons_get_simple` return a new object to free with its
  `manifold_delete_*`, not one borrowed from the container.
  `manifold_split` and `manifold_split_by_plane` return a
  `ManifoldManifoldPair` by value, and both of its handles need
  `manifold_delete_manifold`. `manifold_ray_hit_vec_get` returns a
  `ManifoldRayHit` by value, with nothing to free.
- `manifold_meshgl_options_init()` / `manifold_meshgl64_options_init()` give
  an options struct with every field empty and `struct_size` set. Start from
  them rather than a zeroed struct, which makes upstream abort.

## License

0.5.0 (and the sys crates at 4.0.0) are Apache-2.0 only, matching upstream
manifold. 0.4.x / 3.5.x and earlier stay Apache-2.0 OR MIT. If your license policy (`cargo deny`, for example) let
these crates through on MIT alone, allow Apache-2.0. From 4.0.1, which `~4.0` picks up, `manifold3d-sys` is
`Apache-2.0 AND MIT AND Apache-2.0 WITH LLVM-exception`, because it ships musl and libc++ files for its
`wasm32-unknown-unknown` build. Allow `Apache-2.0 WITH LLVM-exception` too. `manifold-csg-sys` stays Apache-2.0.

## AI prompt

If you would rather hand this to an assistant, the following is enough context:

> I am upgrading the Rust crate `manifold-csg` from 0.4.2 to 0.5.0 (or
> `manifold3d`, same versions). From 0.5.0 the code lives in `manifold3d`,
> and `manifold-csg` re-exports it. Please change my `Cargo.toml` to
> `manifold3d = "0.5"` and rename `manifold_csg::` paths to `manifold3d::`
> (or keep `manifold-csg = "0.5"` if I ask to keep the name). A direct
> `manifold-csg-sys` dependency becomes `manifold3d-sys = "~4.0"`. Rename
> the env vars `MANIFOLD_CSG_LIB_DIR`, `MANIFOLD_CSG_LIB_KIND` and
> `MANIFOLD_CSG_NO_SCCACHE` to `MANIFOLD3D_*` wherever I set them. Then make
> these changes:
> - `Manifold::as_original()` now takes an `id`: call `as_original(-1)` to
>   keep the old behavior.
> - Replace `Manifold::compose(..)` with `Manifold::batch_union(..)`, and
>   `CrossSection::compose(..)` with `CrossSection::batch_union(..)`.
> - The global circular quality setters (`set_circular_segments`,
>   `set_min_circular_angle`, `set_min_circular_edge_length`,
>   `reset_to_circular_defaults`) are gone. Pass a
>   `CircularQuality { .. }` to `sphere`, `cylinder`, `revolve`,
>   `CrossSection::circle` and `offset` instead, where the code relied on
>   them. Plain segment counts still work. Replace
>   `get_circular_segments(r)` with
>   `CircularQuality::default().segments_for(r)`.
> - A segment count passed to `Manifold::revolve` with an angle below 360
>   used to be the number of divisions across that angle. It is now a
>   full-circle count. Rewrite `revolve(&cs, n, deg)` with `n > 2` and
>   `deg < 360` as
>   `revolve(&cs, CircularQuality::for_divisions(n, deg), deg)`.
> - Drop the property index from `calculate_normals(idx, angle)` and
>   `smooth_by_normals(idx)`. Normals are now always in MeshGL property
>   channels 3-5 (the old index counted after position, so an old index of
>   3 meant channels 6-8): fix any code that reads normals at a fixed
>   offset in `vert_properties`, and flag code that keeps other properties
>   in channels 3-5. Replace
>   `to_mesh*_with_normals(idx)` / `to_meshgl*_with_normals(idx)` with
>   `calculate_normals(angle)` followed by the plain getter. If the mesh
>   was built with its own normals in channels 3-5, do not recompute them:
>   set bit 1 in `run_flags` on the MeshGL options instead, and ask me if
>   unsure which case applies.
> - `warp` and `warp_batch` now drop smoothing tangents. Where a warp is
>   followed by `refine` and relied on earlier smoothing, add
>   `calculate_normals(angle)` and `smooth_by_normals()` after the warp.
> - `Manifold::smooth_f32`, `smooth_f64`, `smooth_f64_with_context` and
>   `smooth_out` are gone. Use `smooth_by_normals` (after
>   `calculate_normals` if needed), or pass halfedge tangents through
>   `MeshGL64::new_with_options` with
>   `MeshGL64Options::new().halfedge_tangents(..)`, then `refine`. Ask me if
>   the intent is unclear.
> - Replace `MeshGL::new_with_tangents(v, n, t, tan)` with
>   `MeshGL::new_with_options(v, n, t, MeshGLOptions::new().halfedge_tangents(tan))`,
>   and `MeshGL64::new_with_tangents(..)` likewise with `MeshGL64Options`.
> - Replace `cs.bounds_rect2()` with `cs.bounds()`, which returns a `Rect`
>   (`min()`, `max()`, `dimensions()`), and drop uses of `Rect2`.
> - `CrossSection::simplify` now raises every tolerance to a floor scaled
>   to the coordinates, so `simplify(0.0)` is no longer a no-op. Where code
>   passed 0, ask me whether to pass `1e-6`, the old default. It matches 3.x
>   only below coordinates of about `5e5`.
> - `Manifold::set_tolerance(t)` is gone. If the code wanted later booleans
>   to merge within `t`, call `.with_precision(t / scale)` on each input,
>   where `scale` is its largest absolute bounding box coordinate. If it
>   wanted detail removed, use `.simplify(t)`. Replace `get_tolerance()`
>   with `epsilon()`. Ask me if unsure which was meant.
> - Booleans of primitives (`cube`, `sphere`, ...) and `from_mesh_f32`
>   meshes now run at float precision. Where code compares triangle or
>   vertex counts, or needs double precision, call
>   `.with_precision(Manifold::MIN_RELATIVE_PRECISION)` on one input.
> - `extrude`/`revolve` of an empty profile and `trim_by_plane` of an empty
>   manifold are no longer errors: replace status checks for that case with
>   `is_empty()`.
> - Mesh constructors keep degenerate triangles and redundant coplanar
>   vertices: add `.remove_degenerates()` where code relied on them being
>   cleaned.
> - A negative extrude scale, a zero `mirror` normal and a bad plane in
>   `split_by_plane` / `trim_by_plane` now give `InvalidConstruction`, and a
>   non-finite `hull_pts` point gives `NonFiniteVertex`: flag code that
>   passed them on purpose.
> - `MeshGL::merge()` / `MeshGL64::merge()` take a tolerance: use
>   `merge(0.0)` for the old behavior. Remove `MeshGL::tolerance()` /
>   `MeshGL64::tolerance()` calls.
> - `FillRule::Negative` is gone: reverse each ring and use
>   `FillRule::Positive`.
> - `RayHit` is `#[non_exhaustive]` with new `crossing` and `original_id`
>   fields, so replace any `RayHit { .. }` literals. Its `face_id` is now a
>   `u32` input face ID, not a triangle index: flag any code that indexes
>   triangles with it.
> Also check code that reads mesh runs (`num_run`, `run_original_id`,
> `backside`) after a boolean: primitives now share original ID 0, so call
> `.as_original(-1)` on each input that should get its own run. Check
> tests that pin vertex counts after `Manifold::simplify` (upstream's
> decimation changed), calls to `Manifold::revolve` with a zero or negative
> angle (zero is now an error, negative revolves the other way), code
> that reads `face_id()` from a mesh whose input had no face IDs (it is now
> empty), code that expects `decompose` to split off internal voids (they
> now stay with their shell), and spheres whose segment count came from
> `set_circular_segments` (spheres now round it up to a multiple of 4, not
> down).
