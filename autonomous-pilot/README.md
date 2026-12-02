# Field Scout private synthetic prototype 0.19 — verified synthetic development only

No real customer data, public deployment, paid APIs, automatic field-entry clearance, pesticide or fertilizer recommendations. This is a separate local test application, not a replacement for the deployed V7.3.0 app. Preserve all previous data and packages. The verified source ZIP contains no private records, secrets or installed environment.

## Start a new synthetic trial on a PC

Use Python 3.10+ (tested Python 3.11), and install `python -m pip install Pillow==11.1.0 shapely==2.1.2` in a separate virtual environment if practical. Unzip into a new directory. From that directory:

```text
python setup_private_trial.py NEW_TRIAL_DIRECTORY
python launch.py --registry NEW_TRIAL_DIRECTORY/registry.sqlite3 --assignment-scopes NEW_TRIAL_DIRECTORY/scopes.json --data-dir NEW_TRIAL_DIRECTORY/data
```

The new trial uses invented ocean locations for **browser-emulated GPS only: never travel there**. The launcher opens the loopback private application, port 8766 by default, prints separate temporary owner/technician tokens and keeps data in the chosen directory. Stop the server to revoke the tokens. Keep roles in separate browser profiles or devices; a private collection profile cannot switch role or registry. No automatic migration. Use a new trial directory for each new registry and use a different browser profile for a different registry; do not clear an old browser profile to get around the enrollment guard. Browser local records and backups are not encrypted by this prototype; protect the device and storage. The legacy launcher remains available for the separate prior synthetic workflow.

For a controlled physical test ONLY, the owner can explicitly choose a safe, permitted noncustomer test point: `python setup_private_trial.py NEW_DEVICE_TRIAL --test-center LAT LON --confirm-noncustomer-permitted`. This creates an invented polygon and two synthetic visits around that point locally, not a surveyed field, real access authorization or crop observation. Do not place markers or enter any crop area without independent permission and safe conditions. The first synthetic window is current, the second begins roughly two days later; do not accelerate a real agronomic decision for testing. The private LAN option requires the host's explicit RFC1918 IPv4 address and a trusted TLS certificate/key (`--private-lan-ip ... --tls-cert ... --tls-key ...`). Do not bypass certificate warnings, open router ports, or expose the server publicly. Physical iPhone Safari, camera, GPS, certificate trust and secure actual LAN transfer are still acceptance gates; automated emulation is not equivalent. A technician can report blocked access without a GPS fix.

## Collect, review and monitor

On the technician profile connect with the technician token, open an authorized visit and follow the one-photo-at-a-time tasks. A fresh GPS fix and current synthetic collection window are required at capture; an incorrect fix retains the pending picture for a retry. Preserve the original file. After collection synchronize. The office profile uses the owner token and can inspect images, record judgment linked to original evidence, and acknowledge technician help. The technician receives acknowledgment but never owner judgment. Synchronization is bounded, retry-safe full authorized replay, not optimized delta sync. Offline storage, camera file format compatibility, browser quota, and token/device protection require physical tests.

After synchronization, open **Plant monitoring and repeat photography** from the private collector. It is an online-only page using the same registry/evidence archive. Register the marker using distinct original whole and detail images from one visit and UTC date; the owner reviews identity and may leave the species Unknown. Assign a later authorized visit at the identical site and geometry version before the decision deadline. Both reference and follow-up visits must be explicitly authorized for the technician; the system never grants reference access automatically. Record found/not found/moved/unsafe; owner explicitly confirms same-plant identity or rejects the match; only verified measurements generate descriptive mm/day. Retrieve/retire stations safely. This workflow does not establish a representative density estimate, growth prediction, herbicide resistance, or treatment recommendation. Monitoring commands require a connection; collected photos and help remain offline-first.

## Candidate sampling drafts (owner only)

After enrolling as owner, select an authorized current-geometry visit, count, seed and proposed UTC date. Generate candidate interior points and export the held JSON draft only. It is not a live assignment, access clearance, route, or statistically representative estimate. Incomplete or stale-geometry layouts fail closed; existing records and permissions remain unchanged. Physical device, agronomic and privacy gates still apply.


## Controlled assignment preparation and individual device credentials (0.14–0.15)

Synthetic development only. Export a held candidate draft from the office. Stop the source trial after synchronizing and exporting device backups. Create and verify a three-store backup as described below; keep its separately stored scopes.json. Then prepare a NEW copy, for example:

```
python assignment_promotion.py VERIFIED_BACKUP SOURCE_SCOPES.json DRAFT.json NEW_TRIAL --technician yes --acknowledge SYNTHETIC-ONLY-STOPPED-SOURCE
```

This defaults to a held assignment. Only for an explicitly approved synthetic test, supply --synthetic-clearance-until with an ISO timestamp no more than 48 hours after the proposed start. Never use this to authorize entry into real fields. Confirm PREPARED.json is present and preparation succeeded; retain the old copy. Launch the new trial with its registry.sqlite3, scopes.json and data directory, a separate port and fresh browser profile. Never operate diverging copies as one active trial.

For individual credentials (optional synthetic mode), issue one grant locally for each device. Supply one --visit per authorized visit, using IDs in the explicit scope file. Example:

```
python device_access.py NEW_TRIAL/registry.sqlite3 NEW_TRIAL/device-access.sqlite3 issue NEW_TRIAL/scopes.json --role technician --visit VISIT_ID --hours 24
python launch.py --registry NEW_TRIAL/registry.sqlite3 --assignment-scopes NEW_TRIAL/scopes.json --data-dir NEW_TRIAL/data --device-access NEW_TRIAL/device-access.sqlite3 --port 8767
```

Issue an owner device credential separately with --role owner and its explicitly allowed visits. Copy the issued token privately to its intended test profile; never share tokens or store them in source. The launcher disables shared role tokens when this ledger is configured. Inspect the local ledger with the inventory action. Renew using:

```
python device_access.py NEW_TRIAL/registry.sqlite3 NEW_TRIAL/device-access.sqlite3 renew NEW_TRIAL/scopes.json DEVICE_ID --hours 24
python device_access.py NEW_TRIAL/registry.sqlite3 NEW_TRIAL/device-access.sqlite3 revoke DEVICE_ID
```

Renew defaults to the prior scope; explicit --visit flags replace it within the configured role ceiling. Renewal invalidates the previous token and retains the same device ID. Revocation denies subsequent online requests, not already cached records, offline use or requests already underway. Keep each device profile private. Preserve exports; device-bound recovery requires --device-scope with an explicitly reviewed JSON list of authorized visit IDs. Do not restore stale credential databases; issue new credentials after recovery. No actual customer records or public server exposure.


## Digest-verified photograph synchronization (0.16)

Synchronization checks original SHA-256, byte size, MIME and immutable record context. Unchanged photographs are not retransmitted. New and missing originals still transfer. If a conflict or corrupt original is detected, retain the device record and investigate; do not reset or delete the local archive. Interrupted transfers may be retried. After restoring an older verified archive, run synchronization with properly authorized device credentials; missing device originals are reuploaded. Never overwrite an active archive, bypass scope checks or restore stale credentials. Legacy endpoints remain available; no database migration. Metadata requests still scale with record count; large-archive and physical-device trials remain open.

## Bounded metadata batching (0.17)

The paired browser and server use batches of at most 16 photo receipts or manifest events, with a 256 KiB metadata ceiling. Every original is still hash-checked, scope is enforced, missing originals are transferred separately and interrupted sync is safe to retry. Legacy single-record requests remain supported. Exact source head f3d6955ba496c94f2226976e72977cddbc9820ea passed full CI 46784165398 and quadrat CI 46784165410. Six unchanged photos required one receipt batch and three metadata pages, no original transfers. Do not use for real data or infer physical device performance. All-record scans remain a scalability limitation.

## Sampling-point guidance (0.18)

Before capture, check location from a safe stationary place. Confirm the point only when field and radius plus GPS accuracy pass. Inside the authorized field, a coarse straight-line direction may be displayed; it is not a route, permission to enter, or proof of safety. Otherwise request help. Preview creates no evidence, expires, and save obtains a separate fresh fix. Exact head 946ae7dc8993d80c75d4111931a799abc20aca3f passed full CI 46784990950 and quadrat 46784990958. Save location is not proof of original capture location; physical phone and field testing remain open.

## Pending original recovery (0.19)

After technical screening, accepted original is stored locally before final save. A pending photo is not assigned or synced. Reopen the same profile to recover it; save only within 30 minutes and with fresh GPS at the original assigned point. If expired or blocked, export the original and explicitly discard/retake; do not reassign. Failed storage: export or retry before leaving. Exact tested head 5a9b4289a45b91f41725df2153a835f528bc9ea9 passed full CI 46785832495 and quadrat 46785832542, including offline recovery and competing/expired drafts. Resolve or export pending original before device backup, upgrade or rollback. Browser storage eviction and actual iPhone handling still require testing.

## Independent recovery

Keep immutable original records, server databases, scope configuration and private copies of device exports. Stop writes if practical. Create and independently verify a new three-store backup directory on a controlled separate drive:

```text
python private_backup.py create NEW_TRIAL_DIRECTORY/registry.sqlite3 NEW_TRIAL_DIRECTORY/data/private-evidence-092.sqlite3 NEW_BACKUP_DIRECTORY --monitor NEW_TRIAL_DIRECTORY/data/private-monitor-093.sqlite3
python private_backup.py verify NEW_BACKUP_DIRECTORY
```

The backup includes registry, evidence and monitoring history; original photos and hashes and source links are verified. Scope file and device configuration are separate and should be stored securely with the backup documentation. No secrets bundled. Two-store v1 backups remain verifiable. Restore only to new copies and explicitly review role scopes. Never overwrite the active archive or replace a registry silently.

For device exports, use **Export local synthetic backup** before changing devices. A local operator can recover unsynchronized records into a **new** verified evidence DB, preserving the original archive, registry, and JSON export:

```text
python private_recovery.py NEW_TRIAL_DIRECTORY/registry.sqlite3 NEW_TRIAL_DIRECTORY/data/private-evidence-092.sqlite3 DEVICE_EXPORT.json NEW_TRIAL_DIRECTORY/scopes.json RECOVERED_EVIDENCE.sqlite3
```

The role, immutable assignment history, evidence and current explicit scopes are checked. A technician-cached resolution cannot become an owner-created event: it must already exist identically on the server copy. Failure retains the incomplete recovery copy and never reports success. Review the new copy before selecting it in a separate trial data directory; never overwrite live data. This is a recovery-to-archive tool, not direct browser import. Then synchronize the approved restored archive to a fresh device profile.

## Verification and limits

The CI workflow runs the legacy and private synthetic logic and real Chromium integration tests, including cross-role scope, wrong-GPS refusal, offline reload, interrupted sync, linked monitoring, recovery and independent backups. See the run-specific BUILD_INFO.txt and QA_CHECKPOINT.md. Synthetic tests do not validate agronomy or real devices. The current public static roster in the separate existing app and live Supabase RLS have not been remediated. No real records may be imported until privacy, auth, device and field gates are satisfied. Production-grade remote identity, per-person access, revocation, browser storage encryption/management, larger-volume performance and weather/decision-support validation remain separate gates. Autonomous plant recognition has not passed; professional remote review remains the intended initial workflow.

## Historical instructions — prior separate legacy workflow

# Field Scout prototype 0.7 — local synthetic remote-review workflow

**No real field data, production deployment, public server exposure or paid services.** Windows: unzip into a NEW directory, Python 3.10+ installed, double-click START_WINDOWS.cmd. The launcher creates isolated synthetic-data files, opens the stable loopback URL, and prints temporary owner/technician tokens. Do not use a different port for normal work; different browser origins have different local storage. No existing 0.5 archive is automatically migrated. Keep all prior files.

Collect evidence in the app, then open the Local archive panel, paste the technician token and send the saved records. Open Plant monitoring / remote identification from that panel (or /monitor.html); authenticate with the technician token to register an assigned station using distinct whole and detail views and explicit simulated placement permission. The consultant uses the owner token in a separate browser context to complete initial review (Unknown is allowed), enter optional manually verified height, assign an existing later synthetic visit with a decision deadline, review submitted evidence and explicitly confirm same-plant identity. The technician returns using the reference photos and exact marker ID; the consultant can reject the match without merging observations. Record station retrieval before retirement. The old owner-start path is a lab-only unverified station. No automated treatment or identity clearance. Only fictional manifest dates and locations; no travel to the ocean coordinates.

The monitoring page returns metadata and fetches displayed raster photographs individually under archive authorization. It revokes display URLs on session changes. The collector's existing full-archive sync still requires bounded incremental redesign for operational scale. The loopback API and temporary role tokens are NOT production authentication or remote infrastructure; do not expose them to any public network.

Independent paired backup, with server stopped if practical: `py -3 backup_bundle.py create synthetic-data/synthetic-archive-05.sqlite3 synthetic-data/synthetic-monitor-071.sqlite3 D:/NEW_BACKUP_DIRECTORY` (choose an existing parent on a separate controlled drive; new directory only). Verify: `py -3 backup_bundle.py verify D:/NEW_BACKUP_DIRECTORY`. It snapshots the append-only monitoring ledger first, then the source archive, checks hashes, SQLite integrity and all linked photographs. No overwrite. Restore/testing must use copies and a separate data directory, not the originals. The underlying source remains unchanged. The separate growth_weather.py module computes descriptive day-binned heat/rain associations from complete supplied weather records and explicit experimental base temperature. No live weather feed, predictive model or automatically measured height yet.

## Previous collector foundation and research (historical)
# Field Scout autonomous scouting prototype 0.5

Synthetic test only; never enter actual field data. Windows PC: unzip to a new directory and run START_WINDOWS.cmd (Python 3.10+ installed); use the printed temporary tokens in Local archive. The server binds only to 127.0.0.1. Version 0.5 uses separate browser storage and separate `synthetic-archive-05.sqlite3`. No in-place migration from 0.2–0.4: retain previous versions and exports; this schema rejects older files rather than silently changing them. Run `py -3 archive.py --backup synthetic-backup-NEW.sqlite3` for an independent archive backup; use a new filename. Test a copy with `--db`, never overwrite a prior archive. No cloud, credentials, actual fields or paid APIs.

Field mode: follow one guided photo task at a time. Fictional fields are in open ocean, **do not travel there**. Simulate arrival, or test location using emulated browser GPS. A fresh fix is required at every device-test save; wrong/stale/imprecise/other-site fixes refuse the save and retain pending picture. A visit requires all three tasks at every assigned sampling point. Field, year, geometry, visit and site are separate; old visits cannot complete new assignments. Test repeat visits and year changes using the simulated date selector under Data and recovery. Office review shows separate visit histories, site photos, help and judgment. Safety holds are simulated and not permission to enter a real field. Sample points are fictional test points, not an agronomically representative collection protocol.

Archive: independently validates synthetic visit/site context, exact geometry version, time window and fresh location; preserves original bytes and SHA256, additive transfers, conflicts rejected, paired interpretation only within a visit/site, owner-only output via temporary token. Browser mode switches are demonstration only, not authenticated accounts. The server is strictly loopback; **do not expose it publicly**. Device-test geolocation can be emulated and is not tamper-proof or physical iPhone validation.

Optional research model: `python archive.py --model-dir PATH` requires local safetensors, config and preprocessing files, PyTorch, transformers, Pillow. No weights bundled or downloaded by app. Initial general-purpose model is rejected for autonomous weed ID; regional research experiment also failed the autonomous ID gate (82.5% accepted precision and 6/16 false weed calls on crops at score 0.90). The public research artifact is packaged separately from the app. Model output always requires review; no treatment recommendations. No live agronomic model is enabled by default.

Tests: `node test_engine.js && node test_mission.js`; `python test_manifest_consistency.py`; `python test_archive.py`; `python test_vision_benchmark.py`; `python test_public_vision_smoke.py`; `python test_vision_provider.py`; `python test_simulated_browser.py`; with Chromium/Playwright, `python test_prototype.py`, `python test_archive_browser.py`, `python test_vision_browser.py`. See TEST_RESULTS.txt and VISION_EVALUATION.md. CI is on a draft test branch, not deployed.

Still requires: representative regional model validation, actual iPhone camera and GPS, safe private field geometry and roster import, secure remote sync, privacy/RLS audit, agronomic density/stage/label/rate validation. No actual field scouting or spray decisions verified. Existing production/test main untouched.