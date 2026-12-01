# RC3 candidate workflows and evidence boundaries

## Execution and recovery

Use `intake SOURCE --cache CACHE` to reuse unchanged source inventories; a parser upgrade changes the cache key. `build JOB DRAWING.dxf --checkpoint BUILD.json` saves a proof linking the manifest, builder, library and DXF hash. Repeating the command verifies the proof before skipping generation. When the proof or source changes, use a new output and checkpoint. A failed native job retains its artifacts, log, and circuit. Review the CAD session and evidence before a documented manual reset.

Use `oqa DRAWING.dxf --job JOB --mode auto` to adapt review depth. Lite runs integrity, native DXF and supplied geometry/contract checks. Standard adds encoding, symbols and duplicate dimensions. Advanced adds independent plotting and more expensive render verification when source artifacts are supplied. Auto weighs sheet, discipline, contract, output evidence and complexity. `accept` remains the separate hard-gate decision. The legacy mode names `light` and `full` still work.

No package command invokes an LLM. Pass compact facts and the unresolved checks between stages instead of re-reading every source. Host Agent model calls and actual Tokens are outside CLI telemetry. The benchmark reports zeros only inside its deterministic local workload.

## Manifest v2 and native entities

- V1 remains millimetres. In V2, `units` sets the model space and `display_units` optionally overrides dimension display. Supported values are `mm`, `cm`, `m`, `in` and `ft`. All geometry, expected dimension measurements, and sheet view center use model units. Paper area and `tolerance_mm` remain millimetres. Viewport scale reflects the physical paper-to-model conversion.
- V2 `ellipse` takes `center`, `major_axis` (vector) and `ratio`. `spline` uses cubic fit `points`. `leader` takes `points` and draws a native arrow leader. `pattern_hatch` supports ANSI31 through ANSI38, optional positive `scale`, and `rings` ordered exterior first, then nonoverlapping interior islands. The original sectional hatch continues to support line/arc edges.
- V2 TEXT accepts `rotation`, `oblique` and `align` (`LEFT`, `CENTER`, `RIGHT`, `MIDDLE_CENTER`). True native MLEADER remains an isolated probe. Check unsupported solid or specialized annotation types separately. DXF readback tests do not guarantee that different AutoCAD builds preserve each entity's native storage or styling.

## Vector PDF comparison

Use `python -m omnicad pdf-compare reference.pdf generated.pdf controls.json review-output` with `[intake]`. In the JSON control file, set `reference`, `generated` and `tolerance_pt`. Use at least three independent point pairs in page coordinates, including a noncollinear verification point. `--method affine` requires a fourth independent point. Give `--crop LEFT BOTTOM RIGHT TOP` for a local overlay in generated-page coordinates.

The comparison produces missing and extra vector/text coordinates, maximum matched shift, control residual and a two-color PNG. A raster-only page can be previewed with Poppler. Image interpretation and engineering dimensions still require review. The parser preserves cubic paths as curves, including when a PDF represents a circle by Bézier segments. Rotation, custom page units, clipped graphics, form XObjects, point-origin text ambiguities, and optional-content groups require separate interpretation. The command returns a review hold (2). It cannot certify a rebuilt drawing.

## Explicit AutoCAD version binding

An executable reported by installed inventory and the exact release ProgID can make a version-specific route eligible. AutoCAD may expose only one application through the Windows Running Object Table. The currently bound application's version and executable are checked before any drawing opens. If the registered route or live session is ambiguous, the original DXF is the manual handoff. Cross-version support requires the real host combinations listed in the acceptance report. [Autodesk ActiveX Application Object](https://help.autodesk.com/cloudhelp/2024/ENU/AutoCAD-ActiveX-Reference/files/GUID-0225808C-8C91-407B-990C-15AB966FFFA8.htm)

If the requested version is installed but its version-specific COM registration points elsewhere, `doctor` may show `attach_only`. In that case, the requested application must already be running and visible in the ROT. A wrong version, executable, or missing ROT entry stops the job before opening a drawing.
