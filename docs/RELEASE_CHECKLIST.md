# Release checklist

## Automated checks
- [ ] Source syntax check passes
- [ ] Workflow regression tests pass
- [ ] Packaged runtime / FFmpeg smoke test passes
- [ ] Actual Windows GUI startup smoke test passes
- [ ] Portable ZIP artifact is created
- [ ] Single-file exe passes its self-test, conversion and GUI startup smoke tests
- [ ] Single-file exe and its `-licenses.zip` are attached next to the ZIP
- [ ] ZIP contains `licenses/` with GPL-2.0, GPL-3.0, LGPL-3.0, python, pillow, pillow-heif, numpy, imageio-ffmpeg, pyinstaller and libultrahdr licence files
- [ ] `THIRD_PARTY_NOTICES.md` matches the bundled component versions (FFmpeg, pillow-heif and its libraries, numpy, Python)

## File workflow checks
- [ ] Successful conversion produces a verified Motion Photo in `Motion_Photos`
- [ ] Original HEIC/JPG + MOV pair is placed in `Original_Pairs`
- [ ] Failed conversions leave the source pair untouched
- [ ] Unmatched photos and videos remain in the source
- [ ] Existing output/archive names are not overwritten
- [ ] Dry run creates reports without changing source files
- [ ] Manifest history is preserved across repeated runs

## Manual device validation
- [ ] Test a small real iPhone Live Photo batch
- [ ] Verify motion playback in Google Photos on the target Android device (primary acceptance test)
- [ ] If shipping Samsung SEF or Ultra HDR changes, verify those opt-in profiles separately in Samsung Gallery
- [ ] Review the archive and reports before deleting any separate backup

## Publishing
- [ ] Update version number and changelog
- [ ] Publish GitHub release with portable Windows ZIP
- [ ] Confirm release asset can be downloaded and extracted
