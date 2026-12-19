<p align="center"><img src="logo.png" width="120" alt="Aasra logo"></p>

<h1 align="center">Aasra · आसरा</h1>
<h3 align="center">Warm bed , One message away!</h3>
<p align="center"><b>Getting Delhi's empty shelter beds to the people outside.</b></p>

Built for **Winter Hacks 2026** (WeMakeDevs × AWS Builder Center).

> ⚠️ **Prototype. For real help call 14461.** Aasra is not connected to DUSIB or any real rescue team.

> 🚧 **Status:** in development. Ticked features work; unticked ones are planned.

## The problem

On a Delhi winter night, a shelter may have free beds while someone nearby sleeps outside. DUSIB publishes shelter occupancy, but a dashboard does not reach a person on the street with a basic phone.

## What Aasra does

1. **Shelter staff** update the number of free beds.
2. **Staff register people** who have given their consent. Aasra generates bed alerts listing nearby shelters with free beds (simulated as SMS in an on-screen outbox for this prototype).
3. When someone arrives, staff tick **"staying here"** and the alerts stop.
4. When they leave, staff untick it and the alerts resume. Staff can also opt a person out permanently.

## See someone out in the cold? You can help

Many people who need shelter have no phone, are not registered, or don't know shelters exist. Anyone passing by can speak up for them:

1. **Ask first**, if it's safe, whether they would like help.
2. **Open Aasra**, take a photo with the camera (avoid their face) and pin the location.
3. **The rescue team verifies the report** and goes to help, guiding them to a shelter with a free bed.

📞 **Urgent, or Aasra unavailable?** Call DUSIB's shelter control room, toll free **14461**. In a medical emergency, call **112**.

**Designed to help rescue teams like DUSIB's:** a photo, an exact location and a shelter with free beds can save them time searching. _Aasra is a prototype and is not connected to DUSIB, so for real help call 14461._

## Features

- [x] Shelter list
- [x] Staff screen to update free beds
- [x] Staff registration of people with consent (masked phone numbers)
- [x] Simulated SMS alerts (on-screen outbox) for available beds
- [x] "Staying here" toggle and staff opt-out button
- [ ] Photo and location report, taken with the camera
- [ ] Rescue team verification before dispatch
- [ ] Map of shelters, colour-coded by availability (stretch goal)

## Architecture

| Part | AWS service |
|---|---|
| Web app | S3 (private) + API Gateway + Lambda |
| API | API Gateway (HTTP API) |
| Logic | Lambda (Python) |
| Data | DynamoDB |
| Photos | S3 (private bucket, pre-signed links) |
| Text messages | Simulated outbox (DynamoDB) |
| Nightly & morning triggers | EventBridge |
| Infrastructure | AWS SAM, region ap-southeast-2 (Sydney) |

```
Browser → API Gateway (HTTPS) → Lambda (read-only) → S3 (private frontend)
Staff screen → API Gateway → Lambda → DynamoDB
EventBridge (nightly) / manual trigger → Lambda (send_alerts) → DynamoDB (Simulated outbox)
EventBridge (morning) / manual trigger → Lambda (morning_reset) → DynamoDB
Staff outbox screen → API Gateway → Lambda → DynamoDB (Simulated outbox)
Report form → API Gateway → Lambda → DynamoDB
Report form → pre-signed link → S3 (private photos)
Rescue view → API Gateway → Lambda → DynamoDB + S3 (pre-signed view link)
```

## Privacy

- A phone number is stored only with the person's consent.
- Photos are private, used only to verify a report, and deleted when the case closes.
- Reporters are asked to avoid capturing faces.
- No phone numbers, passcodes, AWS keys or photos are committed to this repo.

## Real and simulated data

| Data | Source |
|---|---|
| Shelter names, locations, capacity | Public DUSIB listings |
| Free-bed counts | Simulated for this demo |
| SMS alerts | Simulated in an on-screen outbox (DynamoDB) |
| People and phone numbers | Test data only (masked in the outbox UI) |

## Why SMS is simulated

We planned to text bed alerts to people using Amazon SNS. SMS is not supported on our AWS Free plan project, so we show each message in an on-screen outbox instead. With SMS access, and DLT registration for sending at scale in India, these messages would go to people's phones.

## Limitations

- SMS alerts are simulated in an on-screen outbox because SMS is not supported on our AWS Free plan project. There is no reply or "STOP" option; staff handle opt-outs.
- CloudFront is blocked on new AWS Free plan accounts pending manual account verification, so the frontend is served over HTTPS from a private S3 bucket through API Gateway and a read-only Lambda.
- Sending at scale in India needs DLT registration.
- Staff access uses one shared passcode, checked in Lambda. This is a prototype shortcut, not production-grade authentication.
- A browser cannot fully stop gallery uploads, so every report is checked by a person before action.
- A real rollout needs a partnership with shelter operators.

## Run it locally

_Setup steps will be added with the code._

## Demo

- **Live app:** https://3svdcve9uk.execute-api.ap-southeast-2.amazonaws.com/prod/
- **Video:** _link coming soon._

## AI tools used

- **Claude:** idea review, logo and README drafting.
- **Antigravity coding agent :** project scaffolding and code assistance, as directed by the author.

## Credits and licence

- All application code was written during Winter Hacks 2026.
- Third-party code and assets: none yet. Any added will be credited here with its licence.
- Shelter information comes from public DUSIB listings.
- Released under the [MIT License](LICENSE).

## Team

Anishka Khurana
