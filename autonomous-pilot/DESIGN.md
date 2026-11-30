# Autonomous scouting pilot — charter v0.1
Status: approved direction, experimental implementation only. Supersedes the feature freeze for isolated research, not production gates. Preserve V7.3.0 and the V7.4 review branch.

## Outcome
Replace routine crop-consulting work with an evidence-driven decision system. A novice adult using an iPhone must follow one plain-language instruction at a time without agronomic judgment. The age-ten analogy is a usability benchmark, not permission for children to enter hazardous fields. Qualified review remains required for consequential decisions until independently validated and legally appropriate.

## Work packages
1. Evidence acquisition: private versioned field polygons, crop-year snapshots, GPS accuracy/age checks, task IDs, offline photo blobs, durable transaction receipts, retry and recovery. Never silently assign ambiguous positions or years. Use a calibrated sampling frame and scale; representative locations plus targeted anomalies, not a fixed six-section grid. Preserve originals and provenance.
2. Quality and vision: blur/exposure/coverage checks, reference-object detection, calibrated regional species classification, abstention, multiple-view requests, density and size with uncertainty. No claims of field-wide absence from isolated images. Record model version and raw evidence.
3. Field state: separate observations, inference, predicted risks, confirmed crops/traits, prior treatment reports and unknowns. Preserve field/year history and planned vs reported applications.
4. Planner: crop-stage, weather, history, due deadlines, coverage floors, access and safe-entry checks; route optimization subordinate to urgency. Preload tasks for offline operation. Unknown treatment/entry status blocks field access; no routing through unsafe terrain.
5. Agronomy: regional extension sources and versioned rules; weed, crop stage, disease, pest, fertility and abiotic triage; request lab tests where evidence cannot resolve diagnosis. Treatment/no-treatment alternatives, economic thresholds and explainable costs. Exact product registration and current label constraints, crop traits, prior use, timing, weather, resistance and rotational checks. Missing information blocks approval. No invented rates or automated issuance.
6. Outcomes: farmer-reported application date triggers evidence-based revisit; compare paired samples; distinguish escapes/new emergence/possible injury; never diagnose resistance from photos alone. Reports and recommendations remain drafts until approved; no automatic third-party communication.
7. Security: public app currently exposes roster; no real polygons/photos on public repository or prototype. Owner-only protected storage, least-privilege collection access if a separate operator is ever authorized, signed-out and cross-account tests. Backup originals plus metadata and restore test. No production changes, expenses or migrations without separate approval.
8. Deployment: compare available commercial alternatives and local/cloud vision accuracy and cost. Keep provider interface replaceable; no API secret in browser. Offline acquisition remains usable without AI/network. Prefer deterministic software for repeatable calculations. Enforce cost cap before paid processing.

## Gates
A: synthetic workflow: one instruction per screen, photo capture, retry, no skipped task counted complete, durable local receipts, reload recovery. Test on iPhone with novice adults; no real data.
B: GPS ground truth, including adjacent fields, stale/absent/uncertain locations; >=99% correct among assigned and report coverage/abstention separately. No silent wrong-year assignment.
C: blinded regional image benchmark, held-out fields/seasons, per-species precision/recall and abstention; proposed >=95% precision for accepted common-species predictions, evaluate missed critical weeds and sampling validity separately.
D: independent agronomist review of representative seasonal decision scenarios, including no-treatment, missing data, false negatives and rare high-risk conditions. Compare timing, outcomes, total workload and economics; no known critical label failures in test suite, not proof of universal safety.
E: shadow season against normal consulting, with documented disagreements and adjudication. Quantify total owner time, missed deadlines, intervention rate, false assurance, costs and adverse outcomes. Expand autonomy only for independently validated task classes; keep escalation and manual override.
F: production readiness: iPhone offline capture, sync/recovery, independent backup with images, access restrictions, and approved release. No automatic transition based solely on benchmark scores.

## First increment
Standalone synthetic capture pilot separate from live shell and existing IndexedDB. One sample workflow with photo evidence and locally durable receipts. No GPS/AI/chemical validation claim. Next increment: test real iPhone camera/storage and implement boundary assignment with uncertainty using synthetic geometry. Keep all existing application files unchanged.
