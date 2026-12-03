# Live2Motion v1.5.0 — Obsidian Champagne Design System

**Theme policy:** one permanent dark theme. No light theme, system theme, appearance selector or theme switching.

## 1. Design direction

A premium desktop media utility: understated, calm, precise and image-led. The visual direction is Obsidian Champagne—true black surfaces, graphite elevation, warm ivory typography and restrained champagne accents.

Avoid neon, excessive gradients, glass blur, bright outlines, decorative glow, oversaturated status colours and unnecessary animation.

## 2. Colour tokens

| Token | Hex | Use |
|---|---|---|
| canvas | #000000 | Main application background |
| surface-1 | #0B0B0B | Main content panels |
| surface-2 | #111111 | Cards and grouped sections |
| surface-3 | #1A1A1A | Inputs, table rows, popovers |
| surface-hover | #222222 | Hover and pressed backgrounds |
| border-subtle | #292521 | Quiet dividers and card borders |
| border-strong | #40372B | Focused/selected panel borders |
| accent | #C5A46D | Primary actions and key indicators |
| accent-soft | #E8D7B5 | Secondary highlights |
| text-primary | #F4F0E8 | Main headings and body text |
| text-secondary | #A9A29A | Descriptions and supporting labels |
| text-muted | #766F66 | Low-emphasis metadata only |
| success | #75B895 | Successful states |
| warning | #D9A85F | Warnings and fallback states |
| danger | #D97878 | Errors and destructive confirmation |
| info | #8EA9C2 | Neutral information |

Do not use accent gold for every label. Champagne should identify primary actions, current selection and meaningful progress—not decorate every surface.

## 3. Typography

Use installed Windows system fonts; do not require downloaded fonts at runtime.

- Preferred family: Segoe UI Variable when available; fallback to Segoe UI.
- Display title: 30–34 px, semibold.
- Page title: 22–26 px, semibold.
- Section title: 15–17 px, semibold.
- Body: 12–14 px.
- Supporting text: 10–11 px; never use muted text for critical instructions.
- Numeric metrics: tabular numerals where supported.
- Filenames and paths: monospaced or Segoe UI with clear wrapping/truncation and copy affordance.

## 4. Iconography and visual language

- Use one consistent line-icon family (Lucide-style).
- Default icon size: 16–20 px; section icons may be 22–24 px.
- Prefer labelled buttons for important actions.
- Icon-only buttons require accessible names/tooltips and generous hit areas.
- Use a 4/8 px spacing rhythm, restrained corner radii and consistent card padding.
- Avoid emoji as interface icons.

## 5. Application shell and navigation

Recommended desktop shell:
- Top header: brand mark, product name, current workspace, status and compact application menu.
- Left navigation: Overview, Convert, Queue, History, Diagnostics, Settings.
- Main content: one focused workspace at a time.
- Bottom status strip: current processing state, output root shortcut and version.

Navigation should not hide an active batch. A persistent queue/progress summary remains visible while the user visits other views.

## 6. Screen specifications

### Overview
- Welcome/title area with concise description.
- Source folder and output root cards.
- Scan summary: matched pairs, unmatched photos, unmatched videos, already completed, duplicates and warnings.
- Main call to action: Scan folder / Start conversion, according to current state.
- Recent batch summary and last-run status.
- Clear output structure preview: Motion_Photos, Original_Pairs and reports.

### Convert
- Source and output selection.
- Conversion profile and HDR policy summary.
- Options: automatic HDR detection (default), SDR-only fallback, archive originals, keep subfolder structure, Samsung compatibility profile and worker policy.
- Preflight scan result before starting.
- Confirmation when archive-originals is enabled, explaining that source files are removed only after a verified archive copy.

### Queue
- Table columns: filename/pair, source type, HDR state, video codec, status, progress and output path.
- Filters for All, Queued, Processing, Complete, Failed, Unmatched and Duplicate.
- Actions: Pause, Resume, Cancel after current pair, Retry selected, Open source and Open output.
- Per-item details panel with actionable error explanation.

### History
- Previous batches and timestamps.
- Summary counts, source/output root, selected processing profile.
- Open report/manifest and reveal output folder.
- History must not claim files still exist without checking the filesystem.

### Diagnostics
- Application/runtime versions, FFmpeg and Ultra HDR bridge versions.
- Self-test for HEIC decoder, auxiliary image support, encoder, Motion Photo writer and filesystem permissions.
- Export a local diagnostic bundle. Never include photo/video contents by default.

### Settings
- Archive-originals default (enabled).
- HDR policy (Auto preserve when valid; SDR fallback).
- Video policy (copy/remux where possible; never silently transcode HDR).
- Samsung compatibility profile.
- Worker policy and resource limits.
- History/report retention.
- Privacy controls and update-check preference.
- About/version/license notices.

## 7. Components and states

### Buttons
- Primary: champagne fill with near-black text.
- Secondary: graphite fill, warm ivory text and subtle border.
- Destructive: muted red treatment with explicit confirmation.
- Disabled: low contrast but readable; include reason when practical.

### Progress
- Thin champagne progress indicator on a graphite track.
- Show percent, completed/total and current filename.
- Distinguish scanning from conversion, verification and archiving.
- Never present verification/archive steps as if conversion percentage were still advancing.

### Status labels
- Success: muted sage.
- Warning/fallback: warm amber.
- Error: muted crimson.
- Informational/queued: cool neutral blue/grey.
- Do not communicate status by colour alone; always include text or icon.

### Dialogs and notifications
- Use custom themed dialogs for in-app confirmations, errors and summaries.
- Native Windows file/folder pickers may remain native if styling them reliably is impractical.
- Every destructive or irreversible action requires a clear explanation.
- Do not use blocking modal alerts for each item in a large batch; aggregate results.

## 8. Motion and interaction

- Use restrained 120–180 ms transitions for hover/focus and view changes only where Tkinter can perform them reliably.
- Avoid animations during heavy processing.
- Respect keyboard focus and reduced-motion preferences if animation is added.
- Keyboard: Enter activates focused primary action, Escape closes non-destructive dialogs, Ctrl+O opens folder selection, Ctrl+Enter starts after preflight, Ctrl+P pauses/resumes when safe.
- Navigation or window resizing must not interrupt the worker.

## 9. Layout and accessibility acceptance

- Minimum target window: 1000 × 700 px; preferred initial size: 1180 × 820 px.
- Must remain usable on 1366 × 768 and common laptop scaling settings.
- No clipped buttons, hidden progress text or inaccessible bottom controls.
- Test at 100%, 125%, 150% and 200% Windows display scaling.
- Maintain visible keyboard focus.
- Important text should meet practical contrast expectations against its actual surface; muted text is not used for essential content.
- Long paths and filenames must wrap, truncate with tooltip, or be copyable.

## 10. Technical UI implementation note

The current application is Tkinter-based. The redesign should first establish a reusable palette/style layer and reusable widgets. Standard Tk widgets, ttk widgets, text/log views and custom dialogs all need explicit styling. Changing only the root window background is not an acceptable implementation.

The design is accepted only after every screen and interaction state is reviewed at target window sizes.
