---
name: publishing-marketplace
description: Collect all verified 3D files, DfAM/geometry metrics, print settings, renders, compliance flags, and a standardized publish_manifest.json ready for 3D-printing marketplaces (MakerWorld, Printables, Cults3D, Etsy). Use whenever the user asks to prepare a model for publication, export a publish pack, or collect marketplace metadata.
---

# Publishing Marketplace Pack (`u1 publish-pack`)

Use this skill whenever the user wants to **publish, list, or package a 3D model** for marketplaces such as **MakerWorld, Printables, Cults3D, and Etsy**.

The goal is a single deterministic, reusable handoff folder (and optional `.zip` archive) with zero manual copy-paste errors and verified compliance flags.

## 1. Collect everything the tool can extract automatically first

Run `python scripts/u1 publish-pack` on the model (`.3mf`, `.stl`, `.obj`, or `.glb`):

```bash
python scripts/u1 publish-pack MODEL.3mf -d models/publish/<slug> \
  --slug <slug> \
  --title "Working English Title" \
  --gcode path/to/plate_1.gcode \
  --etsy-auto-qem \
  --bundle-zip path/to/<slug>-publish-pack.zip
```

What `u1 publish-pack` produces automatically:
1. **3D files (`file_3d/`):**
   - `<slug>.stl` — binary STL, watertight-checked, grounded on `Z=0` and centered on XY for universal drop-in across slicers.
   - `<slug>.3mf` — clean slicer project copy (when input is `.3mf`), plus optional `--extra-file` (`.step`, `.scad`, or secondary `.3mf` variant).
   - `PRINT_GUIDE.txt` — English buyer print guide (exact dimensions in mm, verified print settings, color/finishing note, AI disclosure if applicable, license).
2. **Etsy-compliant upload pack (`etsy_pack/`):**
   - Strictly checks **max 5 files**, **each file or `.zip` `<= 20 MB`** (`< 19.5 MB` safe target), and **filenames `<= 70` chars** using only `[a-zA-Z0-9._-]` (Etsy does not allow renaming files after upload).
   - If the universal `.stl` exceeds `19.5 MB`, compresses it to `<slug>-etsy.zip`. If the zip still exceeds `19.5 MB` and `--etsy-auto-qem` is passed, runs curvature-preserving GPU/C++ QEM (`post-replay` OBJ mode) and verifies watertightness while keeping the full-resolution `.stl` untouched in `file_3d/`.
3. **Geometry & DfAM (`geometry` in `publish_manifest.json`):**
   - Exact `bbox_mm` (`[W, D, H]`), `triangles`, `vertices`, `watertight`, `mesh_errors`, `dfam_warnings`, `bed_contact_area_mm2`, `part_count`.
4. **Print settings & estimates (`print_settings`):**
   - Auto-extracted from `.3mf` (`Metadata/project_settings.config`, `3D/3dmodel.model`, `paint_seam`, `paint_color`) and real G-code (`--gcode` or embedded `.gcode.3mf` via `u1 check-gcode`): `printer_ref`, `material`, `layer_height_mm`, `initial_layer_mm`, `wall_loops`, `infill_percent`, `infill_pattern`, `supports_required`, `support_type`, `support_style`, `support_angle_deg`, `brim_required`, `seam_position`, `estimated_print_time_min`, `estimated_filament_g`, `estimated_filament_g_per_tool`.
   - Sets `slicer_origin` accurately and sets `makerworld_print_profile_compatible: true` **only** when the `.3mf` was exported by **Bambu Studio** using a stock Bambu Lab printer profile (otherwise `false` → upload as Raw Model Files).
5. **Media (`media/`):**
   - Six faithful CPU mesh renders (`hero_3_4`, `front`, `side_left`, `side_right`, `back`, `bottom`) plus embedded `slicer_preview.png` from `.3mf` if present.
   - Copies supplied real print photos (`--photo`) and cover images (`--cover`, `--cover-etsy`).

## 2. Confirm non-derivable provenance, media & policy flags (one plain question at a time)

Check `missing_fields` and `portal_readiness` in the JSON returned by `u1 publish-pack`. Never invent or silently assume these values — confirm any unknown item with the user and re-run with the matching flags:

| Field | CLI flag | Values / rule |
| --- | --- | --- |
| Color & finishing | `--color-mode`, `--extra-finishing` | `monocolor` \| `multicolor_3mf` \| `multi_part_color` \| `hand_painted_in_photos`; note paints/magnets/screws/glue |
| Origin & AI disclosure | `--origin-type`, `--ai-geometry` / `--no-ai-geometry`, `--ai-images`, `--ai-tool` | `cad_parametric` \| `manual_sculpt` \| `ai_assisted` \| `ai_generated_refined`; list AI tools used |
| Human refinement | `--human-work` | Concise summary of manual CAD/sculpt/mesh cleanup, base grounding, DfAM, orientation, test print (essential for Etsy & transparency) |
| Photo accuracy | `--photos-match` | `exact` \| `hand_painted_note_required` \| `different_scale_note_required` |
| Content rating | `--content-rating` | `sfw` \| `artistic_sensual` \| `nsfw_explicit` |
| IP & license | `--ip-status`, `--license`, `--distribution` | `original` \| `public_domain` \| `needs_review`; `private_use` \| `cc_by_nc` \| `commercial_membership`; `multi_platform` \| `makerworld_exclusive` |
| Real photos & privacy | `--photo`, `--cover`, `--cover-etsy`, `--privacy-checked` | Real printed photos are mandatory for MakerWorld; verify zero faces/documents in background before setting `--privacy-checked` |

## 3. Portal policy rules enforced in `portal_readiness`

- **MakerWorld:**
  - `ai_used_geometry: true` **automatically excludes** `makerworld_exclusive` → use Standard (`multi_platform`) with the mandatory **AIGC** flag.
  - Real printed photos (`has_real_print_photos: true`) are mandatory.
  - If `makerworld_print_profile_compatible: false` (e.g. `.3mf` from Snapmaker Orca / OrcaSlicer), upload as **Raw Model Files** (`.stl` + `.3mf`), not as a Print Profile.
- **Cults3D:**
  - Mandatory `Made with AI` flag when `ai_used_geometry: true`.
  - Rename the uploaded cover image using English SEO keywords.
  - Optional turntable video: `MP4`/`WebP` **`< 10 MB`**, max **`800×800 px`**, no HDR.
- **Printables:**
  - Mandatory `AI` tag when `ai_used_geometry: true` + explicit note if photos show hand-painted finishes on a monocolor file.
- **Etsy:**
  - Strict `etsy_pack/` validation: `<= 5` files, each `<= 20 MB`, filenames `<= 70` chars (`[a-zA-Z0-9._-]`).
  - Include AI disclosure + human refinement summary in the listing description when `ai_used_geometry: true`.
  - If `content_rating: artistic_sensual`, provide a censored primary cover (`--cover-etsy`, opaque bar or strong blur). `nsfw_explicit` is blocked.

## 4. Standard `publish_manifest.json` (`schema_version: "1.0"`)

Always deliver `publish_manifest.json` alongside `file_3d/`, `etsy_pack/`, and `media/` so downstream listing tools or agents can generate portal posts without re-inspecting raw meshes.
