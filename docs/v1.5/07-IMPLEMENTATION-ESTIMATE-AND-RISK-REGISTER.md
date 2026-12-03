# Live2Motion v1.5.0 — Implementation Estimate and Risk Register

**Estimate type:** engineering effort estimate, not a delivery promise.  
**Baseline:** v1.2.0 stable branch.  
**Target:** one consolidated v1.5.0 public release.  
**Planning branch:** beta/v1.5.0.

## 1. Headline estimate

For one experienced developer working close to full time, with representative iPhone HDR samples and access to Android devices for testing:

- **Optimistic:** 30 focused working days (about 6 weeks).
- **Planning estimate:** 40–45 focused working days (about 8–9 weeks).
- **Conservative:** 55 focused working days (about 11 weeks).

For part-time work (roughly 15–20 focused hours per week), plan approximately **10–16 calendar weeks**. Real-device testing, access to source samples and any format-specific issues can extend this.

These ranges are for the full scope described in the v1.5 blueprints. They are not a promise that work will be completed in the background or on a fixed date.

## 2. Workstream estimate

| Workstream | Focused working days | Main uncertainty |
|---|---:|---|
| UX detail, design tokens and screen prototypes | 3–5 | Tkinter layout/resizing and custom dialog work |
| Architecture, models, manifest and regression harness | 4–6 | Migrating existing CLI/GUI without regressions |
| Apple HEIC HDR detection and gain-map proof of concept | 5–10 | Auxiliary image extraction and interpretation metadata |
| Ultra HDR encoding and Motion Photo 1.0 writer | 5–8 | MPF/GContainer offsets, metadata and independent parser validation |
| Video preservation and Samsung compatibility profile | 3–6 | Codec/container combinations and proprietary SEF behaviour |
| Dashboard, queue, file safety, recovery and history | 5–8 | Safe pause/cancel/recovery and large batch behaviour |
| Preview, diagnostics, performance and automation | 3–6 | HDR preview limitations and watch-folder edge cases |
| Windows packaging, CI, device testing and release hardening | 5–8 | Native bridge packaging and device/app variation |
| **Total** | **33–57** | HDR and Samsung compatibility are the largest risks |

The headline 30/40–45/55 day ranges are planning bands. The detailed workstream sum is wider because some tasks can be combined or reduced after the proof of concept; the conservative case should use the high end of the detailed estimate.

## 3. Suggested milestone sequence

| Milestone | Deliverable | Estimated elapsed full-time effort |
|---|---|---:|
| M0 | Design acceptance and sample/fixture inventory | 1 week |
| M1 | Premium shell, reusable components and screen flow | 1–2 weeks |
| M2 | HDR detector and Apple gain-map proof of concept | 2–3 weeks |
| M3 | Ultra HDR writer and standards-based Motion Photo packaging | 1–2 weeks |
| M4 | Queue, dashboard, archive/recovery and reports | 1–2 weeks |
| M5 | Preview, diagnostics, performance and optional automation | 1 week |
| M6 | Regression, packaging and real-device validation | 1–2 weeks |

Milestones overlap where practical. Do not treat each row as a guaranteed sequential calendar block.

## 4. Largest schedule risks

### A. Apple HDR gain-map interpretation — HIGH
HEIC auxiliary image access is not the same as complete gain-map interpretation. Apple metadata, orientation, colour spaces, gain-map scaling and headroom all need to be understood. If the chosen library does not expose the required information, a HEIF box parser or alternate native library may be required.

**Mitigation:** secure several genuine HDR HEIC samples early, build a command-line proof of concept, compare source and reconstructed HDR output, and do not start UI integration until the data path is demonstrated.

### B. Ultra HDR + Motion Photo packaging — HIGH
Ultra HDR JPEG uses MPF and gain-map metadata. Motion Photo 1.0 adds GContainer semantics and a terminal video item. A malformed offset can create a file that looks like JPEG but fails HDR or motion playback.

**Mitigation:** implement independent parsers/validators and synthetic fixtures before real-device testing. Test every offset and length boundary.

### C. Samsung SEF compatibility — HIGH
The existing v1.2 Samsung trailer is a separate compatibility mechanism. It must not be assumed to coexist with the strict terminal-video Motion Photo 1.0 profile.

**Mitigation:** treat Google/Android standards and Samsung SEF as separately named profiles until a real file is proven on target Samsung Gallery versions.

### D. HDR video preservation — MEDIUM/HIGH
MOV files may carry HEVC, 10-bit video, PQ/HLG signalling, Dolby Vision metadata, audio and rotation metadata. Simple stream copy may not work for every source/container combination.

**Mitigation:** inspect inputs with ffprobe; use stream-copy where valid; do not silently transcode or tone-map; preserve a safe failure path.

### E. Real-device validation — MEDIUM/HIGH
Gallery versions, OS versions and settings affect HDR rendering and motion playback.

**Mitigation:** maintain a small device/app compatibility matrix and separate structural format validation from device playback evidence.

## 5. What we need before implementation starts

1. A few genuine iPhone Live Photo exports with their matching MOV files.
2. At least two genuine HDR HEIC examples if available, including one known to show HDR on an Apple device.
3. One ordinary SDR pair for regression testing.
4. Target Android device(s) and gallery apps/versions for testing.
5. A decision on whether a Google/Android standards profile is the first guaranteed profile, with Samsung SEF kept separate until validated.

Do not publish personal photos or video samples in the public repository. Store fixtures privately or generate sanitised/synthetic fixtures for CI.

## 6. Scope controls

To protect the consolidated release:
- The single-theme design and all core conversion/file-safety requirements are mandatory.
- Ultra HDR preservation and SDR fallback are mandatory goals, but must pass the proof-of-concept gate. If Apple gain-map translation cannot be made trustworthy, do not ship a false HDR result.
- Samsung Ultra HDR Motion Photo support must not be claimed until proven on-device. A validated Google/Android standards profile may ship first with Samsung compatibility clearly labelled if the two cannot be combined.
- Watch-folder automation and update checking are lower priority than conversion correctness, archive safety and diagnostics.
- If schedule pressure appears, defer optional automation rather than weaken validation.

## 7. Quality strategy — reduce mistakes

- Keep main on v1.2.0; use beta/v1.5.0 for all work.
- Commit small, reviewable changes.
- Add tests with each module, not at the end.
- Use immutable input fixtures and expected outputs.
- Verify generated files with an independent parser, not only their writer.
- Test failure paths: interrupted writes, destination full, archive failure, invalid metadata and cancellation.
- Run the complete Windows CI suite after integration milestones.
- Track device evidence separately from code-level validation.
- Keep a known-good v1.2.0 regression fixture and compare outputs.
- Never call a feature complete based on a successful build alone.

## 8. Honest delivery expectation

A usable visual prototype can be ready much sooner than the full release, but it is not the v1.5.0 product. The HDR work is the schedule's biggest unknown. A clean Ultra HDR proof of concept with genuine Apple HEIC inputs is the best early predictor of the final timeline.

The target is not “finish quickly”; it is “ship one release that we can trust”.
