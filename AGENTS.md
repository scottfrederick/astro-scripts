# AGENTS.md

Guidance for AI agents working in this repo. `README.adoc` is the user-facing
documentation (usage, workflows, a per-script command reference); read it first.
This file covers the conventions and domain knowledge an agent needs *before*
changing code — things not obvious from any single file.

## What this repo is

Command-line helpers for processing astrophotography data captured with a ZWO
**ASIAIR**, through [Siril](https://siril.org) and
[PlanetarySystemStacker](https://github.com/Rolf-Hempel/PlanetarySystemStacker).
Two families: `planet-*` (lucky-imaging planetary) and `astro-*` (deep-sky
preprocessing, linear processing, HOO, HDR, export). There is no build step and
no test suite; the scripts are run directly against image files on disk.

`analysis/` is a self-contained subproject with its own `README.adoc`:
`star_shape_analysis.py` scores light frames for star clarity (FWHM) and
tracking-error streaking, and critically separates the two via position-angle
concentration (aligned elongation = tracking/guiding; random = optics/seeing).
This overlaps with but is distinct from `astro-measure`, which reports FWHM and
moonlit state for the preprocessing pipeline; `analysis/` is the deeper
sub-culling diagnostic. Run it through the `run_analysis.sh` wrapper, not the
raw Python — the wrapper activates the venv and fixes `LD_LIBRARY_PATH` for
numpy/scipy on NixOS. See `analysis/README.adoc` for metrics and culling
thresholds.

## The central concept: a session

A **session** is one night's imaging of one target. It is the unit everything
is organised around, and it has one subtlety that is easy to get wrong:

> A session is named for the **evening it began**, but it runs past midnight.
> Frames captured after midnight belong to the previous evening's session.

Concretely, a session captured on the evening of 2026-11-18 that runs until
02:00 is **all** the 2026-11-18 session — including the 00:00–02:00 frames whose
calendar date is 2026-11-19. The rule for assigning a frame to a session is:
take the frame's local capture time, **shift it back 12 hours**, and use the
resulting date. So anything from noon to the following noon is one session.

This is implemented as `night_of()` (and the minutes-since-noon framing in
`astro-import`'s window logic). The logic is currently **duplicated** in
`astro-preprocess` and `astro-import` — if you change the rule, change both, and
keep them identical. (Factoring these shared helpers into a sourced library is a
reasonable future change but has not been done; don't do it as a drive-by.)

Why it matters per session:
- **Flats** are matched to their session by this same rule. Flats shot just
  after midnight (e.g. 00:01) belong to the evening-before session, and lights
  that end at 23:53 pair with them correctly. Each session is calibrated with
  **its own** flats — do not pool flats across nights.
- **Darks** are picked per session, closest in sensor temperature to that
  session's lights, so nights shot at different cooler setpoints get their own.
- **Moonlit** state is decided per session (`astro-measure moon`).

## The on-disk layout

Deep-sky raw data is `target / filter / session`:

```
~/Astro/<target>/<filter>/<session>/Light/*.fit
~/Astro/<target>/<filter>/<session>/Flat/*.fit
```

- `<filter>` is one of `none`, `broadband`, `narrowband`, `dualband`.
- `<session>` is the evening date, `YYYY-MM-DD` (see above).
- Results go to `~/Astro/<target>-processed/<filter>/`.
- Calibration masters (darks, biases) live in `~/Astro/Calibration`.

The **filter is not recorded anywhere in the data.** The camera is one-shot
colour and the filter (Optolong L-Pro, L-eXtreme, …) is a screw-in the ASIAIR
never writes to the filename or the FITS header. It exists only as the
`<filter>` directory level, supplied by the user. Do not try to infer it from
headers — there is no `FILTER` keyword. A single night can mix filters (a few
hours L-Pro, then L-eXtreme); that night is imported once per filter, split by
clock time.

The ASIAIR storage itself has **no** filter or session folders. It stores
lights under `Plan/Light/<target>/` (target names have spaces, e.g. `IC 1805`)
and target-less flats under `Plan/Flat/` and `Autorun/Flat/`, named only by
timestamp. `astro-import` is what turns that flat layout into the
`target/filter/session` tree above; it also strips spaces from target names
(`IC 1805` → `IC1805`) and copies each frame's `_thn.jpg` thumbnail alongside it.

### How the storage is connected

The same ASIAIR storage reaches the laptop two ways, and both are acceptable:

1. **External SSD**, unplugged from the ASIAIR and plugged into the laptop.
   Mounts at `/run/media/<user>/<volume label>`, where `<volume label>` is the
   drive's label (the user's own naming of the SSD — e.g. `ASIAIR`); inside it
   the ASIAIR app keeps its data in an `ASIAIR/` folder. So with a drive labelled
   `ASIAIR`, `Plan`/`Autorun` sit at `.../ASIAIR/ASIAIR/Plan` — two levels deep,
   and the doubled name is a coincidence of the label matching the app's folder,
   not a required convention.
2. **ASIAIR directly over USB.** Typically mounts at `/run/media/<user>/asiair`
   (lowercase label), with `Plan`/`Autorun` **at the mount root** —
   `.../asiair/Plan`, no extra `ASIAIR/` level.

Because of (1) vs (2), the "card root" (the folder that directly contains `Plan`
and `Autorun`) may be the mount point itself or an `ASIAIR/` subfolder of it.
`astro-import`'s `card_root()` resolves both shapes, and `--card` / `$ASIAIR_CARD`
may point at either the mount or the inner folder. Note the volume **label
casing differs** (`ASIAIR` vs `asiair`) between the two connection modes; do not
assume a single casing when matching mount names.

## Conventions when editing

**Bash scripts** (`astro-import`, `astro-preprocess`, `astro-hoo`,
`astro-linear`, `astro-palette`, `astro-export`): `#!/usr/bin/env bash`,
`set -euo pipefail`, usually `shopt -s nullglob`. Each defines `usage()`,
`die()`, and (where relevant) `warn()`. Match the surrounding style.

**The header comment block is load-bearing.** In the bash scripts, `usage()` is

```sh
usage() { sed -n '2,/^$/s/^# \{0,1\}//p' "$0"; }
```

It prints the top-of-file comment block (from line 2 to the first blank line) as
the `--help` text. That same text is pasted verbatim into the per-script entry
in `README.adoc`'s command reference. So when you change a script's options or
behaviour: update the header comment, and update the matching
`=== <script>` block in `README.adoc` to keep them in sync.

**Python scripts** (`astro-hdr`, `astro-measure`, `planet-*`):
`#!/usr/bin/env python3`, `numpy` + `astropy`.

**Dates** are absolute `YYYY-MM-DD`. Example dates in this repo's docs and FITS
data are in late 2026; don't assume they are relative to "now".

## Verifying changes

There is no test harness. Verify against real data:

- Use `-n` / `--dry-run` (most scripts support it) to see the plan without
  touching files.
- `bash -n <script>` for a syntax check.
- The ASIAIR storage, when mounted, is the source of truth for raw layout;
  `astro-import` finds it under the usual mount roots, or honours `--card` /
  `$ASIAIR_CARD` (see "How the storage is connected" for the SSD vs direct-USB
  mount shapes and label casing).

Do not commit without asking first.
