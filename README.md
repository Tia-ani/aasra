<p align="center"><img src="logo.png" width="120" alt="Aasra logo"></p>

<h1 align="center">Aasra · आसरा</h1>
<h3 align="center">Warm bed. One message away!</h3>
<p align="center"><b>Getting Delhi's empty shelter beds to the people outside.</b></p>

## Demo video

Watch the demo (under 3 minutes) showing the live app and the AWS services running: **https://youtu.be/fUFFqR43l-Y**

- **Live app:** https://3svdcve9uk.execute-api.ap-southeast-2.amazonaws.com/prod/
- The staff console is passcode-protected, because it can change live data. The demo video shows the full staff flow.

Built for **Winter Hacks 2026** (WeMakeDevs × AWS Builder Center).

> ⚠️ **Prototype. For real help call 14461.** In a medical emergency call **112**. Aasra is not connected to DUSIB or any real rescue team.

> ✅ **Status:** Live prototype on AWS (`ap-southeast-2`, Sydney).

## The problem

On a Delhi winter night, a shelter may have free beds while someone nearby sleeps outside. DUSIB publishes shelter occupancy, but a dashboard does not reach a person on the street with a basic phone.

## What Aasra does

1. **Shelter staff** update simulated free-bed counts for 13 real DUSIB shelters.
2. **Staff register people** who have given their consent. Aasra generates bed alerts listing up to 3 nearby shelters with free beds as simulated SMS in an on-screen Outbox. Alerts are bilingual — Hindi first and English below — and include helpline **14461**. Hindi appears in the outbox messages and in the app name only.
3. When someone arrives, staff mark **"Staying here"** — the alerts stop and the shelter's free beds decrease by 1 atomically.
4. When they leave (or during the daily 11:00 AM IST morning reset), alerts resume and the bed is released. Staff can also opt a person out permanently.

## See someone out in the cold? You can help

Many people who need shelter have no phone, are not registered, or don't know shelters exist. Anyone passing by can speak up for them:

1. **Ask first**, if it's safe, whether they would like help.
2. **Open Aasra → Report**, take a photo with the camera (avoid their face) and attach the GPS location.
3. **The simulated rescue team verifies the report** and assigns a shelter with a free bed, then closes the case (which deletes the private photo).

📞 **Urgent, or Aasra unavailable?** Call DUSIB's shelter control room, toll free **14461**. In a medical emergency, call **112**.

**Designed to help rescue teams like DUSIB's:** a photo, an exact location and a shelter with free beds can save them time searching. _Aasra is a prototype and is not connected to DUSIB, so for real help call 14461._

## Features

- [x] Shelter list of 13 real DUSIB shelters with colour-coded availability (`Full`, `Few beds`, `Beds free`)
- [x] Staff console to update simulated free beds
- [x] Staff registration of people with consent (masked phone numbers)
- [x] Bilingual (Hindi first, English below, with helpline 14461) simulated SMS alerts in an on-screen Outbox + nightly EventBridge schedule
- [x] "Staying here" toggle, "Left", daily morning reset, and permanent staff opt-out
- [x] Photo and location report, taken with the camera (private S3 pre-signed upload)
- [x] Simulated rescue team verification, shelter assignment, and case closure (deletes photo)
- [x] Map of shelters, colour-coded by availability

## How to use

### Shelter staff (`Staff sign-in` in footer)
1. Enter the shared staff passcode (stored in `sessionStorage` for the current tab only).
2. **Beds tab:** Use `−` / `+` or type a number (0 to DUSIB capacity) and click **Save**.
3. **People tab:** Click **+ Register person**, enter a 10-digit Indian **test** mobile number, choose their area, tick the consent box, and submit. Only masked numbers (`+91 XXXXX XX210`) are ever returned or displayed. Use **Staying here**, **Left**, **Opt out** (under **More**), or **Run morning reset (demo)**.
4. **Alerts tab:** Click **Send alerts now** to generate bilingual (Hindi + English) simulated SMS alerts for all `active` people (also runs nightly at 9:00 PM IST via EventBridge).

### Passers-by (`Report` page)
1. Ask first if it is safe.
2. Tap **Take photo** (avoid faces; JPEG/PNG, max 3 MB).
3. Tap **Use my current location** to attach Delhi GPS coordinates and add an optional note (max 200 chars).
4. Submit — the photo uploads directly to a private S3 bucket via a 5-minute pre-signed POST.

### Rescue team (`Staff` → `Rescue` tab)
1. Open the incoming report, inspect the private short-lived photo thumbnail, and open the Google Maps pin.
2. Click **Verify report** (`New > Verified`).
3. Choose a shelter with free beds and click **Assign shelter** (`Verified > Assigned`; atomically decreases free beds by 1).
4. Click **Close & delete photo** (`Closed`; deletes the private photo from S3).

## Architecture

| Part | AWS service |
|---|---|
| Web app | S3 (private bucket) + API Gateway (HTTPS) + read-only Lambda |
| API | API Gateway (HTTP API) with route throttling |
| Logic | Lambda (Python 3.13, arm64, least-privilege IAM per function) |
| Data | DynamoDB on-demand (`Shelters`, `People`, `Outbox` with 7-day TTL, `Reports`) |
| Photos | S3 (private bucket, 3 MB pre-signed POST, 5-min signed GET, deleted on close + 7-day lifecycle) |
| Text messages | Simulated outbox (DynamoDB) |
| Schedules | EventBridge (9:00 PM IST nightly alerts, 11:00 AM IST daily morning reset) |
| Infrastructure | AWS CloudFormation / SAM (`template.yaml`), region `ap-southeast-2` (Sydney) |

```
Browser → API Gateway (HTTPS) → Lambda (serve_frontend, read-only) → S3 (private frontend)
Public shelters → API Gateway → Lambda (shelters) → DynamoDB (Shelters)
Staff console → API Gateway → Lambda (update_shelter, people, update_person) → DynamoDB
EventBridge (9 PM IST) / POST /alerts/send → Lambda (send_alerts) → DynamoDB (Outbox, 7-day TTL)
EventBridge (11 AM IST) / POST /reset/morning → Lambda (morning_reset) → DynamoDB
Report form → POST /reports → Lambda (create_report) → DynamoDB (Reports) + pre-signed S3 POST
Report form → pre-signed S3 POST (max 3 MB) → S3 (private photos)
Rescue view → GET/PATCH /reports → Lambda (list_reports, update_report) → DynamoDB + S3 (signed GET / delete on close)
```

## Privacy

- A phone number is stored only with explicit consent, and only test numbers should be used in this prototype.
- Full phone numbers are never returned by any API, never placed in URLs (an opaque `personId` UUID is used instead), and never stored in the Outbox.
- Photos are private, used only to verify a report, deleted from S3 when the case closes, and automatically expired after 7 days by an S3 lifecycle rule.
- No reporter identity is stored on reports. Reporters are asked to avoid capturing faces.
- No phone numbers, passcodes, AWS keys or photos are committed to this repo.

## Real vs simulated

- **Real:** 13 DUSIB shelter names and capacities (from public DUSIB listings, 18–19 Dec 2026) and the live AWS infrastructure in `ap-southeast-2` (Lambda, API Gateway, DynamoDB, S3, EventBridge, CloudFormation/SAM).
- **Simulated:** free-bed counts, SMS delivery (shown in an on-screen bilingual Outbox), and the rescue team workflow (not connected to DUSIB — for real help, call **14461**).

| Data / component | Status |
|---|---|
| 13 shelter names, locations, capacities | Real (public DUSIB listings, 18–19 Dec 2026) |
| AWS backend, API, database, schedules, storage | Real (`ap-southeast-2`, Sydney) |
| Free-bed counts | Simulated for this demo |
| SMS alerts (Hindi + English, with helpline 14461) | Simulated in an on-screen Outbox (DynamoDB); Hindi appears in the outbox messages and in the app name only. |
| Rescue team workflow | Simulated in the staff console (not connected to DUSIB) |
| People and phone numbers | Test data only (masked in all API responses and UI) |

## Why SMS is simulated

I planned to text bed alerts to people using Amazon SNS. SMS is not supported on my AWS Free plan project, so I show each message in an on-screen outbox instead. With SMS access, and DLT registration for sending at scale in India, these messages would go to people's phones.

## Limitations

- **SMS is simulated:** SMS is not supported on my AWS Free plan project, so bilingual (Hindi first, English below) alerts appear in a staff-only Outbox instead of going to phones. Sending real SMS at scale in India also needs DLT registration and DLT-approved templates for both Hindi and English messages. There is no reply or "STOP" option; staff handle opt-outs.
- **CloudFront:** CloudFront was blocked on my account (it required AWS Support verification), so the frontend is served over HTTPS from a private S3 bucket through API Gateway and a read-only Lambda.
- **Simulated data & rescue team:** Free-bed counts and the rescue workflow are simulated for the demo; Aasra is not connected to DUSIB.
- **Prototype staff authentication:** Staff access uses one shared passcode passed as a `NoEcho` deploy parameter and checked in constant time in Lambda. This is a prototype shortcut, not production-grade authentication.
- **Camera capture caveat:** A browser cannot fully block gallery uploads, so every report is verified by a person before dispatch.
- **Real rollout:** Deploying in production requires partnerships with DUSIB and shelter operators.

## Future work

- Real SMS delivery once available (with DLT-approved bilingual templates).
- A Hindi interface for reporters and staff.
- Integration with DUSIB's rescue teams.

## How to deploy

Prerequisites: AWS CLI v2 configured for `ap-southeast-2` (e.g. `aws login --profile aasra`) and Python 3.

1. **Create an S3 bucket for packaged Lambda artifacts** (one-time):
   ```bash
   aws s3 mb s3://<YOUR_ARTIFACTS_BUCKET> --region ap-southeast-2 --profile aasra
   ```
2. **Package and deploy the SAM template** (pass `StaffPasscode` at deploy time — **never commit it**):
   ```bash
   mkdir -p .aws-sam
   aws cloudformation package \
     --template-file template.yaml \
     --s3-bucket <YOUR_ARTIFACTS_BUCKET> \
     --output-template-file .aws-sam/packaged.yaml \
     --region ap-southeast-2 \
     --profile aasra

   aws cloudformation deploy \
     --template-file .aws-sam/packaged.yaml \
     --stack-name aasra \
     --capabilities CAPABILITY_IAM \
     --region ap-southeast-2 \
     --profile aasra \
     --parameter-overrides StaffPasscode=<YOUR_CHOSEN_PASSCODE>
   ```
3. **Seed the 13 real DUSIB shelters** (with simulated free-bed counts):
   ```bash
   python3 scripts/seed_shelters.py \
     --table <SheltersTableName_FROM_OUTPUTS> \
     --region ap-southeast-2 \
     --profile aasra
   ```
4. **Point `frontend/config.js` at your `ApiUrl` output and upload the frontend:**
   ```bash
   ./scripts/deploy_frontend.sh
   ```
5. **Run unit tests locally:**
   ```bash
   python3 -m unittest discover -s tests -v
   ```
6. **Reset demo data before recording** (asks for confirmation; touches only this stack's tables and photos bucket):
   ```bash
   python3 scripts/demo_reset.py
   ```

## Demo

- **Live app:** https://3svdcve9uk.execute-api.ap-southeast-2.amazonaws.com/prod/
- **Demo video (under 3 minutes):** https://youtu.be/fUFFqR43l-Y
- The staff console is passcode-protected, because it can change live data. The demo video shows the full staff flow.

## AI tools used

- Claude (Anthropic): used to evaluate the idea, for the logo design, for the README and writeup drafts, and to explain concepts I did not know.
- Antigravity: coding assistance while building the app.
- Google Flow: AI-generated opening illustration clips in the demo video. These are labelled "AI-generated illustration" in the video.
- The video voiceover is my own voice.

All design decisions, testing, and deployment were done by me.

## Credits and licence

- All application code was written during Winter Hacks 2026.
- Third-party libraries and map data:
  - [Leaflet 1.9.4](https://leafletjs.com/) (loaded via cdnjs) — BSD-2-Clause License.
  - Map tiles by [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors — Open Database License (ODbL).
- Shelter names, locations and capacities come from public DUSIB listings.
- Released under the [MIT License](LICENSE).

## Team

Anishka Khurana
