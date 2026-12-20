<p align="center"><img src="logo.png" width="120" alt="Aasra logo"></p>

<h1 align="center">Aasra · आसरा</h1>
<h3 align="center">Warm bed , One message away!</h3>
<p align="center"><b>Getting Delhi's empty shelter beds to the people outside.</b></p>

Built for **Winter Hacks 2026** (WeMakeDevs × AWS Builder Center).

> ⚠️ **Prototype. For real help call 14461.** In a medical emergency call **112**. Aasra is not connected to DUSIB or any real rescue team.

> ✅ **Status:** Core prototype live. Ticked features work on the public URL; unticked ones are stretch goals.

## The problem

On a Delhi winter night, a shelter may have free beds while someone nearby sleeps outside. DUSIB publishes shelter occupancy, but a dashboard does not reach a person on the street with a basic phone.

## What Aasra does

1. **Shelter staff** update the number of free beds.
2. **Staff register people** who have given their consent. Aasra generates bed alerts listing up to 3 nearby shelters with free beds (simulated as SMS in an on-screen outbox for this prototype).
3. When someone arrives, staff mark **"Staying here"** — the alerts stop and the shelter's free beds decrease by 1 atomically.
4. When they leave (or during the daily 11:00 AM IST morning reset), alerts resume and the bed is released. Staff can also opt a person out permanently.

## See someone out in the cold? You can help

Many people who need shelter have no phone, are not registered, or don't know shelters exist. Anyone passing by can speak up for them:

1. **Ask first**, if it's safe, whether they would like help.
2. **Open Aasra → Report**, take a photo with the camera (avoid their face) and attach the GPS location.
3. **The rescue team verifies the report** and assigns a shelter with a free bed, then closes the case (which deletes the private photo).

📞 **Urgent, or Aasra unavailable?** Call DUSIB's shelter control room, toll free **14461**. In a medical emergency, call **112**.

**Designed to help rescue teams like DUSIB's:** a photo, an exact location and a shelter with free beds can save them time searching. _Aasra is a prototype and is not connected to DUSIB, so for real help call 14461._

## Features

- [x] Shelter list with colour-coded availability (`Full`, `Few beds`, `Beds free`)
- [x] Staff screen to update free beds
- [x] Staff registration of people with consent (masked phone numbers)
- [x] Bilingual (Hindi + English) simulated SMS alerts (on-screen outbox) for available beds + nightly EventBridge schedule
- [x] "Staying here" toggle, "Left", daily morning reset, and permanent staff opt-out
- [x] Photo and location report, taken with the camera (private S3 pre-signed upload)
- [x] Rescue team verification, shelter assignment, and case closure (deletes photo)
- [x] Map of shelters, colour-coded by availability (stretch goal)

## How to use

### Shelter staff (`Staff` tab)
1. Enter the shared staff passcode (stored in `sessionStorage` for the current tab only).
2. **Update free beds:** Use `−` / `+` or type a number (0 to DUSIB capacity) and click **Save**.
3. **Register a person:** Enter a 10-digit Indian **test** mobile number, choose their area, tick the consent box, and click **Register person**. Only masked numbers (`+91 XXXXX XX210`) are ever returned or displayed.
4. **Staying here / Left / Opt out:** Pick a shelter and click **Staying here** to reserve a bed and pause alerts; click **Left** (or **Run morning reset (demo)**) to release the bed and resume alerts; click **Opt out** to stop alerts permanently.
5. **Simulated SMS outbox:** Click **Send alerts now** to generate alerts for all `active` people (also runs nightly at 9:00 PM IST via EventBridge).

### Passers-by (`Report` tab)
1. Ask first if it is safe.
2. Take a photo with the camera (avoid faces; JPEG/PNG, max 3 MB).
3. Tap **Use my current location** to attach Delhi GPS coordinates and add an optional note (max 200 chars).
4. Submit — the photo uploads directly to a private S3 bucket via a 5-minute pre-signed POST.

### Rescue team (`Staff` tab → `Rescue Team — Reports`)
1. Open the incoming report, inspect the private short-lived photo link, and open the Google Maps pin.
2. Click **Verify** (`new → verified`).
3. Choose a shelter with free beds and click **Assign shelter** (`verified → assigned`; atomically decreases free beds by 1).
4. Click **Close & delete photo** (`closed`; deletes the private photo from S3).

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
| Infrastructure | AWS SAM (`template.yaml`), region `ap-southeast-2` (Sydney) |

```
Browser → API Gateway (HTTPS) → Lambda (serve_frontend, read-only) → S3 (private frontend)
Public shelters → API Gateway → Lambda (shelters) → DynamoDB (Shelters)
Staff screen → API Gateway → Lambda (update_shelter, people, update_person) → DynamoDB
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

## Real and simulated data

| Data | Source |
|---|---|
| Shelter names, locations, capacity | Public DUSIB listings (18 Dec 2026) |
| Free-bed counts | Simulated for this demo |
| SMS alerts | Simulated in an on-screen outbox (DynamoDB) |
| Rescue team workflow | Simulated in the staff screen (not connected to DUSIB) |
| People and phone numbers | Test data only (masked in all API responses and UI) |

## Why SMS is simulated

We planned to text bed alerts to people using Amazon SNS. SMS is not supported on our AWS Free plan project, so we show each message in an on-screen outbox instead. With SMS access, and DLT registration for sending at scale in India, these messages would go to people's phones.

## Limitations

- **SMS is simulated:** SMS is not supported on our AWS Free plan project, so bilingual (Hindi + English) alerts appear in a staff-only outbox instead of going to phones. Sending real SMS at scale in India also needs DLT registration and DLT-approved templates for both Hindi and English messages. There is no reply or "STOP" option; staff handle opt-outs.
- **CloudFront is blocked on new Free plan accounts:** Creating a CloudFront distribution requires manual AWS Support verification, so the frontend is served over HTTPS from a private S3 bucket through API Gateway and a read-only Lambda.
- **Simulated data & rescue team:** Free-bed counts and the rescue workflow are simulated for the demo; Aasra is not connected to DUSIB.
- **Prototype staff authentication:** Staff access uses one shared passcode passed as a `NoEcho` deploy parameter and checked in constant time in Lambda. This is a prototype shortcut, not production-grade authentication.
- **Camera capture caveat:** A browser cannot fully block gallery uploads, so every report is verified by a person before dispatch.
- **Real rollout:** Deploying in production requires partnerships with DUSIB and shelter operators.

## Future work

- Real SMS delivery via SNS/DLT-approved bilingual templates.
- Hindi interface for reporters and staff.
- Direct integration with DUSIB's live shelter occupancy feed and rescue dispatch.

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
3. **Seed the 5 real DUSIB shelters** (with simulated free-bed counts):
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
- **Video:** _TODO: add YouTube demo link (under 3 minutes)._
- **Screenshots:** _TODO: add screenshots of Shelter list, Staff screen, Simulated SMS outbox, Report form, and Rescue view._

## AI tools used

- **TODO:** _list AI tools used and how they helped._

## Credits and licence

- All application code was written during Winter Hacks 2026.
- Third-party libraries and map data:
  - [Leaflet 1.9.4](https://leafletjs.com/) (loaded via cdnjs) — BSD-2-Clause License.
  - Map tiles by [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors — Open Database License (ODbL).
- Shelter names, locations and capacities come from public DUSIB listings.
- Released under the [MIT License](LICENSE).

## Team

Anishka Khurana
