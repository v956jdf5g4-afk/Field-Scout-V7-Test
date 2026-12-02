# Field Scout — physical device acceptance checklist

Synthetic/noncustomer test only. No real farmer roster, real field imports, pesticide advice, or field-entry decisions. Do not travel to the default invented ocean coordinates. Never disable TLS/certificate checks or expose the local test server publicly.

## Prepare once on the office PC

Use a fresh extracted verified package and a new trial directory. Keep every prior package and database. Install the documented pinned dependencies in a separate environment. For actual phone GPS, choose a safe, explicitly permitted noncustomer test location. Create a synthetic polygon centered there with `setup_private_trial.py --test-center LAT LON --confirm-noncustomer-permitted` (new directory argument required). The private LAN launcher requires a private IPv4 address and a trusted TLS certificate/key. A trusted phone connection must be established without a security warning; do not proceed otherwise. Keep credentials local and separate owner/technician roles on different browser profiles or devices. If device access or certificate setup is not available, record BLOCKED, not PASS.

## Technician phone — actual Safari camera and GPS

| Check | Expected evidence |
|---|---|
| Open private HTTPS app and connect as technician | No security warning; only assigned visits visible |
| Open the current assignment | One task and sampling instructions visible |
| Check location at assigned point, from a safe location outside it, and with network disabled | Correct point confirmed only with reliable fix; outside/uncertain prompts help, no route or entry authorization; no evidence created by check |\n| Capture ground photo | Actual camera opens; original JPEG/PNG/WebP accepted, not silently converted. HEIC-only capture is an unresolved compatibility gate |
| Verify location and save | Current sufficiently accurate fix accepted; original retained |
| Attempt save from a safe location outside the invented polygon | Refusal; pending picture remains available, not discarded |
| Close app after screened photo and failed GPS, reopen offline within 30 minutes | Pending original and same assignment recovered; no completed record until fresh location passes |\n| Return to approved test point, retry | Saved once, exact original retained, pending slot cleared, no duplicate event |\n| Test stale pending capture, or explicitly choose retake in separate synthetic trial | Stale capture cannot be assigned, export remains available; discard only removes the selected pending photo |
| Photograph an actual noncustomer test target, or explicitly record no distinct visible target after ground photo | Correct outcome; no fabricated whole/detail images; no absence claim |
| Disable network and reload already opened page | Cached assignment and local evidence persist; safe offline collection works |
| Reconnect and synchronize twice | All authorized evidence present once, with originals and hashes; no owner judgment exposed |
| Report blocked access or help | Report works without forcing an unsafe visit |

## Office review

Verify received original evidence, review queue and field/year/site link. Record synthetic professional judgment and acknowledge assistance. Confirm that technician cannot read private judgment. Export local device backup, create independent registry/evidence/monitor bundle, verify it, and recover into a NEW copy; compare original counts and hashes. Stop the test server to revoke its temporary tokens; preserve all test evidence.

## Repeat-plant and station test (separate)

Use permitted noncustomer material and a printed R0 station/scale, after checking printed size against a real ruler. No markers in equipment paths. Test photo framing and dimensions at multiple angles, initial/revisit same-plant confirmation and not-found/moved/unsafe outcomes. Wait for authorized synthetic follow-up window. Do not report measured field growth from uncalibrated images.

## Record results

For each check record PASS, FAIL or BLOCKED, actual phone model/iOS, time, and observation. Share only noncustomer screenshots or logs with credentials/location details redacted. A test is not passed based solely on desktop Chromium emulation. The AI is responsible for troubleshooting, correcting defects, test reruns and documenting verified outcomes. The owner is responsible for physical handling, selecting a permitted location, and factual observations.
