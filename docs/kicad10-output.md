# KiCad 10 output

## Upstream investigation (2026-09-21)

Based on `uPesy/easyeda2kicad.py` master at
`fff10a38619963d7cb1c57d779655a9ea4572e95`. Upstream has two branches, `master` and
`dev`; their code is identical at this point (the differences are in README).
Master already contains version-aware symbol export, including the KiCad 10
property rules, but no CLI format selector and only legacy footprint output.

[PR #187](https://github.com/uPesy/easyeda2kicad.py/pull/187),
“Update KiCad footprint format to v20240108 (KiCad 10 support)”, was closed without
merging. It replaces the old output rather than making it selectable. It was
reviewed as prior work, not cherry-picked: it predates the current exporter,
uses the KiCad 8 footprint version (`20240108`), also uses that footprint version
for symbols, and emits `stroke` inside custom pad primitives, where KiCad 10's
native writer uses `width` and `fill`.

[PR #210](https://github.com/uPesy/easyeda2kicad.py/pull/210) concerns embedded 3D
models and mentions testing with KiCad 10; it does not implement format selection.

## Implementation

`--kicad-version {legacy,10}` selects serialization for symbols and footprints.
KiCad 10 is the default; `legacy` preserves upstream output behavior.
KiCad 10 footprint serialization
uses the shared converted geometry, so pads, paths, model transforms and layer
mapping continue through the existing importer. Custom pad points are retained
as geometry as well as the legacy primitive string.

KiCad 10 libraries use different version numbers:

- Footprints: `20260206`, from
  [pcb_io_kicad_sexpr.h](https://github.com/KiCad/kicad/blob/10.0/pcbnew/pcb_io/kicad_sexpr/pcb_io_kicad_sexpr.h).
- Symbols: `20251024`, from
  [sch_file_versions.h](https://github.com/KiCad/kicad/blob/10.0/eeschema/sch_file_versions.h).

Modern footprint strings are quoted and escaped. Property strings in modern
symbols are escaped too; symbol replacement uses a literal replacement callback
so backslashes survive overwrites. An explicit symbol format cannot be appended
under a different library header. This is not a whole-library migration tool.

## Validation

The deterministic tests in `tests/test_kicad10.py` cover CLI selection, invalid
choices, KiCad 10 defaults, explicit legacy output, custom polygons, both arc
directions and large arcs,
metadata escaping, model paths, duplicate/overwrite handling, padless footprints,
and rejection of mixed symbol formats before API requests or writes.

Native tests are opt-in. Set `KICAD_CLI` to KiCad 10's `kicad-cli` and
`KICAD_PYTHON` to its Python interpreter with `pcbnew` available, then run:

```bash
python -m pytest tests/test_kicad10.py
```

The native symbol test exports SVGs through KiCad. The native footprint test
loads both output modes with `pcbnew`, checks custom copper area and model/field
presence, and compares pad geometry, arc endpoints, midpoints and sweeps. Test
output is temporary.

Local verification on Python 3.12.4 / KiCad 10.0.6:

- Full pytest suite: **197 passed, 69 skipped**. Skips are missing upstream
  reference/cache fixtures and the opt-in reference-generation test.
- The 20 new checks passed, including both native parser integration tests.
- Live `--full --kicad-version 10` exports of C2040 (RP2040), C4363942 (TXU0304),
  and C1591 (capacitor) loaded in KiCad 10 and exported as symbol/footprint SVGs.
  KiCad loaded 57, 12 and 2 pads respectively, including eight custom pads on
  the TXU0304, with one external 3D model reference in each footprint.
- All ten legacy artifacts for those same components matched unmodified upstream
  byte for byte after normalizing the output directory paths.

These checks establish format/parser compatibility and preservation of the
tested geometry, not a datasheet-level electrical or manufacturing review.
