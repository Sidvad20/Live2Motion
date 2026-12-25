# Live2Motion v1.5.2-beta — Ultra HDR and Motion Photo Technical Specification

**Goal:** create a reliable Google Photos Motion Photo 1.0 first. The default is one SDR JPEG with a standards-based GContainer directory and a terminal MP4.

**Product priority:** Google Motion Photo playback first; SDR over HDR; Samsung SEF is a secondary, explicit opt-in. A Samsung SEF footer follows the MP4 and therefore does not satisfy the strict terminal-video condition.

**Status:** strict Google SDR and Ultra HDR writers plus an optional Google-legacy/Samsung-SEF hybrid are implemented. The Google SDR profile is the default. Real-device Google Photos validation remains the release acceptance test.

## 1. Format requirements confirmed by upstream specifications

### Ultra HDR JPEG
Ultra HDR stores a conventional SDR primary JPEG plus an additional gain-map JPEG and metadata. Legacy JPEG readers can display the SDR rendition; compatible readers combine the primary image and gain map to render HDR. The gain map is stored as an additional MPF image and located through MPF/GContainer metadata.

The Android Ultra HDR Image Format v1.1 documentation recommends that implementations seeking maximum cross-platform compatibility support both Ultra HDR v1 and ISO 21496-1 gain-map metadata. Android 15 (API 35) adds platform Bitmap support for ISO 21496-1 metadata; the exact device/app display path still needs testing.

### Motion Photo 1.0
A Motion Photo is a primary still image plus appended video described by Camera and GContainer XMP metadata. The modern format uses GContainer ItemLength to locate media; the older Camera MicroVideoOffset field belongs to Microvideo V1 and is deprecated in Motion Photo Format 1.0.

For an Ultra HDR primary image, the Motion Photo directory must include an item with semantic GainMap, and the GainMap item must appear before the MotionPhoto video item. The MotionPhoto item must be at the end of the file with no bytes after it.

**Implication for v1.5:** replace the current legacy-only offset writer with a dedicated, spec-aware Motion Photo writer. The v1.2 Samsung SEF trailer must not simply be appended to the standards-based file without proving the resulting layout remains valid.

## 2. Input classification

Every still/video pair is scanned before conversion.

### Still-image classes
- SDR_JPEG
- ULTRA_HDR_JPEG
- APPLE_HDR_HEIC_GAINMAP
- SDR_HEIC
- SDR_HEIF
- UNSUPPORTED
- CORRUPT_OR_INVALID

### Video classes
- Container and codec (MOV/MP4, AVC/H.264, HEVC/H.265, AV1 where present).
- Pixel format and bit depth.
- Colour primaries, transfer characteristics and matrix coefficients.
- HDR signalling/metadata when present (for example PQ/HLG and mastering/content-light metadata when available).
- Audio codec and stream presence.
- Duration, frame rate, dimensions and rotation/orientation metadata.

Do not infer HDR solely from file extension, 10-bit depth, a wide-gamut profile or an HDR-looking preview. Detection must be based on validated source metadata and/or a validated gain-map structure.

## 3. Apple HEIC gain-map investigation

Apple documents the auxiliary image type:

urn:com:apple:photo:2020:aux:hdrgainmap

Apple's developer documentation describes the gain map as an 8-bit, single-channel luminance map, untagged, stored in an auxiliary image; it describes the map as one quarter of the original image resolution per dimension and specifies how the map/headroom data should be interpreted. It also identifies metadata checks including HDRGainMapVersion and MakerNote values 33 and 48.

Current pillow-heif documentation exposes auxiliary image IDs through HeifImage.info["aux"] and provides get_aux_image(), but labels auxiliary image reading as beta and currently read-only. Therefore:
- Put HEIF access behind an adapter, not throughout the application.
- Pin and test an explicit pillow-heif/libheif build for the Windows target.
- Verify the decoded primary image is the correct SDR base used with the Apple gain map.
- Preserve orientation and colour profile handling.
- Read Apple gain-map metadata needed to interpret headroom and map values.
- Investigate HEIF item/property parsing for ISO 21496-1 tmap/derived metadata if the chosen library does not expose it.
- Treat unsupported, malformed or ambiguous gain-map metadata as no-valid-HDR; do not guess.

Do not copy the Apple gain-map bytes and relabel them as an Android gain map. The gain-map pixel interpretation and metadata must be translated or regenerated according to the target format.

## 4. Conversion strategies to prototype

### Strategy A — translate source gain map
1. Decode the source SDR base and extract the Apple gain map.
2. Validate Apple metadata and derive gain-map/headroom parameters.
3. Translate the gain-map representation and metadata to Ultra HDR v1 and, where supported, ISO 21496-1 metadata.
4. Encode/package the SDR JPEG plus gain-map JPEG.
5. Compare the reconstructed HDR result against Apple's source rendering/reference workflow.

Advantages: may preserve original capture information with less image transformation.

Risks: Apple's representation and Android's gain-map metadata are not automatically interchangeable; colour, transfer, offsets, orientation and headroom must be exact.

### Strategy B — reconstruct and regenerate
1. Decode the base and source gain map.
2. Reconstruct the intended HDR rendition using Apple's documented source interpretation.
3. Generate an SDR rendition and a new gain map with a controlled conversion pipeline.
4. Use Google's libultrahdr encoder to package a standards-compliant Ultra HDR JPEG.
5. Compare image appearance and HDR reconstruction to the source.

Advantages: uses a reference Ultra HDR encoder and has a clearer supported encode interface.

Risks: re-rendering can change tone mapping, colour and highlight detail; exact source preservation must not be claimed unless measured.

### Preferred prototype order
- Prototype Strategy A first.
- Prototype Strategy B as a fallback/reference.
- Use a small, known-good set of real iPhone HEIC HDR samples.
- Keep both paths behind an adapter until results are compared.
- Do not declare a preferred production path until SDR and HDR visual comparisons, metadata validation and device playback all pass.

## 5. Ultra HDR encoder integration

Google's libultrahdr is the upstream reference codec and supports Windows builds. Its documented API-4 scenario accepts an already-compressed SDR image, compressed gain-map image and gain-map metadata, then combines them into the Ultra HDR format. It also documents ISO 21496-1 support through an appropriate build/API flag.

Proposed integration:
- Build a small native x64 command-line bridge around a pinned libultrahdr revision.
- Define a versioned JSON request/response contract and deterministic exit codes.
- Keep the native bridge isolated from the GUI process.
- Capture stderr/stdout into the diagnostic log.
- Bundle the bridge and all required runtime dependencies in the portable Windows package.
- Record upstream revision, build options and license notices.
- Confirm Adobe gain-map technology notices and all upstream MIT/Apache licensing obligations before distribution.

A Python binding may be evaluated, but the initial design should favour a small isolated executable because the current product already uses subprocess workers and PyInstaller. The bridge choice remains provisional until Windows packaging and test fixture proof-of-concept succeeds.

## 6. Standards-based Ultra HDR Motion Photo container

Target logical item order:

1. Primary — image/jpeg (SDR base JPEG).
2. GainMap — image/jpeg (gain map secondary image).
3. MotionPhoto — video/mp4 (video data, terminal item).

Requirements:
- Primary item first.
- GainMap item before MotionPhoto item.
- Exactly one Primary and one MotionPhoto item.
- MotionPhoto media bytes end the file; no trailer bytes after its end in the strict Google Motion Photo 1.0 profile.
- Container item lengths/padding and offsets must match the actual byte layout.
- Preserve the Ultra HDR JPEG's MPF references to the gain map when adding Motion Photo container metadata.
- Use the current Camera Motion Photo version and GContainer directory/length metadata; do not rely solely on legacy MicroVideoOffset.
- Verify all offsets, lengths, MPF entries, XMP packet boundaries and terminal-video condition independently after writing.

The exact JPEG/MPF/GContainer composition must be implemented from the official format specification and tested with independent parsers. This blueprint specifies semantics and order, not byte offsets or a substitute for the normative standard.

## 7. Optional Samsung and Ultra HDR compatibility profiles

### Default: strict Google Motion Photo 1.0 SDR
- Camera MotionPhoto metadata plus a GContainer directory.
- Item order: Primary, MotionPhoto.
- The MP4 is terminal; no Samsung SEF bytes may follow it.
- This is the default production profile because Google Photos Motion Photo playback is the first priority.
- SDR output is deliberately preferred over HDR in the default workflow.

### Optional Google legacy + Samsung SEF hybrid
- Enabled only when the user selects Samsung Gallery compatibility.
- Uses Google legacy Camera:MicroVideo, MicroVideoVersion, MicroVideoOffset and presentation timestamp fields.
- Adds Samsung Camera:MotionPhoto metadata, the MotionPhoto_Data SEF record and SEFH/SEFT directory trailer.
- The offset includes the Samsung footer bytes after the MP4.
- For Ultra HDR, also writes a Container directory (Primary, GainMap, MotionPhoto). The MotionPhoto length runs to the end of the file, and the 24-byte SEF record header before the MP4 is GainMap padding.
- Because the SEF footer follows the MP4, this is not strict Google Motion Photo 1.0. Google Photos recognition may be less reliable than the default Google-only layout.
- Use this profile only for explicit Samsung-targeted testing; do not silently advertise it as the primary Google output.

### Optional Ultra HDR Google Motion Photo
- HDR preservation is off by default.
- When explicitly enabled and validated, write a strict Google Motion Photo 1.0 container with item order Primary, GainMap, MotionPhoto.
- The MotionPhoto MP4 remains the terminal item when Samsung SEF is disabled.
- The MP4 is H.264 High, 8-bit BT.709, 30 fps, no B-frames, short side at most 1080 pixels, with AAC audio. On a Galaxy S23 Ultra, Google Photos showed HDR photos holding the iPhone's HEVC video as stills, and played a test photo in this form.
- Make, Model, Software, HostComputer, the lens fields and Apple's MakerNote are left out; date, location, exposure and other EXIF stay. On a Galaxy S23 Ultra, the same HDR photo played in Google Photos with and without these fields (MakerNote blanked in both), but Samsung Gallery played it only without them. The strict SDR writer leaves them out too, for the same reason; that has not been tested on a phone.
- If HDR reconstruction or encoding fails, fall back to the standard Google SDR Motion Photo.
- If Samsung SEF is also explicitly enabled, the output is the legacy hybrid profile and must be tested separately in Google Photos and Samsung Gallery.

### Compatibility gate
- A prior Samsung SEF + Ultra HDR sample was confirmed by the user to show motion in Samsung Gallery, but not Google Photos.
- The same exact file must be tested in Google Photos on the target device before claiming Google compatibility.
- Keep the strict Google profile and Samsung-specific profile independently selectable for diagnostics.
- Do not append SEF bytes after a terminal MotionPhoto item in the strict profile.

## 8. Video preservation policy

- Inspect source MOV before choosing the output path.
- Prefer stream-copy/remux into required MP4 container when codecs and stream layout permit.
- Preserve video bit depth, transfer characteristics, colour primaries, matrix, frame rate, rotation, duration and audio where possible.
- Exception: the video inside an Ultra HDR Motion Photo is converted to H.264 (HLG/PQ is tone-mapped), because that is the form Google Photos was seen to play. SDR output keeps the original video, and the original MOV is never changed.
- Do not force H.264 elsewhere.
- Apart from that exception, do not silently tonemap, convert PQ/HLG to SDR, change bit depth or discard Dolby Vision/HDR metadata.
- If stream-copy is not viable, either fail with a clear explanation or offer a separately labelled, user-approved conversion profile.
- Record before/after ffprobe summaries and every re-encoding decision.

## 9. User-facing HDR policy

Default: **Google Motion Photo 1.0 SDR.** This deliberately prioritises reliable motion-photo packaging over HDR preservation.

Optional settings:
- Samsung Gallery: append the Samsung SEF record and directory. This is a separate compatibility profile and may reduce Google Photos recognition.
- Ultra HDR: attempt preservation only for validated supported sources. With Samsung SEF disabled, the output must remain a strict Google Motion Photo 1.0 container.
- HDR failure: produce a valid Google SDR Motion Photo instead; HDR processing must never block standard motion-photo conversion.
- Video policy: preserve/remux where possible; no silent HDR video transcoding.

No HDR brightness, saturation or artificial enhancement slider in the first v1.5 release. Brightness/headroom enhancement controls are deferred until faithful preservation is validated.

## 10. Conversion report fields

At minimum:
- source photo/video relative paths and SHA-256 hashes;
- detected still class and HDR detection reason;
- source video codec, pixel format/bit depth and colour signalling;
- output image class (SDR or Ultra HDR);
- output motion-photo profile (Google spec / Samsung compatibility);
- gain map present/validated and metadata standard(s);
- video remuxed or re-encoded, with reason;
- output size/hash and verification results;
- archive state and paths;
- package/library versions;
- warnings, fallback reason or error code.

## 11. Required references

- [Android Ultra HDR Image Format v1.1](https://developer.android.com/media/platform/hdr-image-format)
- [Android Motion Photo Format 1.0](https://developer.android.com/media/platform/motion-photo-format)
- [Google libultrahdr](https://github.com/google/libultrahdr)
- [Apple HDR gain-map extraction and interpretation](https://developer.apple.com/documentation/appkit/applying-apple-hdr-effect-to-your-photos)
- [pillow-heif HeifImage auxiliary image reference](https://pillow-heif.readthedocs.io/en/latest/reference/HeifImage.html)
- [pillow-heif source project](https://github.com/bigcat88/pillow_heif)

## 12. Proof-of-concept exit criteria

Before integrating HDR into the main application:
- Read a real Apple HDR HEIC and identify primary image, gain-map auxiliary image and required metadata.
- Produce an Ultra HDR JPEG whose SDR base is visually faithful to the source SDR rendition.
- Validate Ultra HDR v1 metadata, MPF and GContainer structure.
- Test ISO 21496-1 metadata emission if supported by the pinned encoder.
- Decode the gain map and verify a plausible reconstructed HDR result against a reference rendering.
- Package the video with Motion Photo 1.0 item ordering and validate terminal video.
- Confirm an ordinary JPEG reader displays the SDR base.
- Confirm compatible Android devices/apps display HDR and motion as expected.
- If any of these fail, the HDR path remains experimental/disabled and SDR conversion remains available.
