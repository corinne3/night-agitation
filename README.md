# Night Agitation

**A radar sees her sitting up. Can the mattress feel it coming, minutes earlier?**

Personal follow-up to the *AI in Healthcare* hackathon (Toulouse Santé Numérique, Clinique Pasteur, December 2026, challenge 1: night-time falls). Our team presented *Guardian 60 GHz* (radar + ML + rules). A radar bed-exit alarm sees the person sitting up — seconds before standing, too late for a carer to get there. This repository explores what an **under-mattress accelerometer** adds: feeling **restless sleep** minutes before the get-up, with the radar kept for posture, presence and pets. No camera, nothing recorded.

> ⚠️ Research prototype. Not a medical device, not clinically validated. Parts are **SIMULATED** and labelled as such everywhere.

## Three horizons, three actors

| Horizon | Signal | Who acts | Result |
|---|---|---|---|
| **Hours** | The person's own get-up times, learned night after night (only times are stored) | The carer plans a visit 15 min before | 82 ± 2 % of *sudden* get-ups warned ≥ 5 min ahead, 0.38 needless pre-alert per night — **simulated nights** |
| **Minutes** | Restlessness rising during sleep (SPC control charts: EWMA + CUSUM, each person is their own baseline) | The carer has time to come | **Real session: alert 154 s before getting up, 0 false alert in 5 min of calm** (1 person, sofa, acted restlessness) |
| **Seconds** | Movement before posture, on a real 60 GHz radar | Only the device: "stay seated, someone is coming" | Movement precedes posture by ~2 s in 93 % of 624 get-ups (public mm-ADL dataset) |

## What I learned

- **Movement tells you it's coming; posture tells you it's happening.** Sitting still at the bed edge, nothing moves: only a radar that sees posture can take over.
- **Raw point clouds beat hand-made features.** PointNet: **83.6 ± 2.2 %** posture accuracy on two unseen people (3 seeds) vs 76.3 % for 32 hand-made features + gradient boosting; "bed edge" precision 62 % vs 34 %.
- **Talking is not restlessness.** An under-mattress accelerometer also feels the voice; the microphone (sound levels only, never recorded) tells them apart: 0 false alert while speaking.
- **A dog is the hardest case.** My 13-kg dog looking for a treat shakes the sofa ~8× harder than I do when I toss and turn. Accelerometer alone → false "strong agitation" within 15 s. With a radar rule "small shape moving, person still → ignore the bed vibration": no alert if the radar always recognises the dog; low-level alerts remain at 78 % recognition (semi-real test: real dog added to my real calm session).
- **The same rule doesn't mean the same thing at home and in hospital.** Nurse in the room → hold the alert. At home → alert anyway: a spouse should not become a night watchman.
- **Generative AI, on a leash.** A local LLM (Ollama) drafts the carer alert from a closed list of actions and must quote the patient file; it never decides the alert level (8/8 guardrail tests).
- **Ideas that failed, kept on record:** "empty bed" from the accelerometer alone (depends on where the phone lies); my simulation made the patient invisible to radar 83 % of the time, real data says 2.9 %.

## Run it

```powershell
pip install -r requirements.txt
copy config.example.json config.json
python run_session.py data\session_20261204_011649               # replay a real session (home mode)
python run_session.py data\session_20261204_011649 --mode pro --patient P006
python tobie.py data\tobie_20261206\accel_phyphox.csv data\session_20261204_011649   # dog on the bed
python habitudes.py data\session_20261204_011649 --sensibilite   # learned get-up times (simulated)
streamlit run interface.py                                       # carer / device / admin / replay
```

Recording a session: a phone under/next to the mattress with [phyphox](https://phyphox.org) (remote access on), a webcam standing in for the radar (motion energy only, no image kept), the PC microphone (levels only):
`python protocole.py --phyphox http://<phone-ip>:8080 --montee` (12 min, voice-guided).

Real-radar experiments need the mm-ADL dataset in `data/mm-adl/` (not redistributed here): `avance_lever.py`, `classif_posture.py`, `pointnet_posture.py` (PyTorch CPU), `get_up_go.py`.

## Data

- `data/session_*`: my own recordings — accelerometer, sound **levels**, webcam motion **energy**, protocol phases. No audio, no image.
- `data/tobie_20261206`: my dog on the sofa (phyphox accelerometer).
- `data/patients_exemple.xlsx`: **invented** patients for the hospital mode (the hackathon's fictitious patient file is not redistributed; results in the docs were computed on it).
- **mm-ADL**: Han, Wang, Bolic — DOI [10.5281/zenodo.22405011](https://doi.org/10.5281/zenodo.22405011).

## Documentation (French)

- [`FONCTIONNALITES.md`](FONCTIONNALITES.md): every feature, its status (real / SIMULATED / to do) and key figure.
- [`ARCHITECTURE.md`](ARCHITECTURE.md): technical file — sensors, detection, fusion, regulation (EU MDR, AI Act, GDPR), all results and limits.

## Limits

One person, a sofa, acted restlessness; posture, second person, learned habits and radar tracking are simulated; the dog test is a montage; nothing is clinically validated.

## Credits

Team *Guardian 60 GHz*: Anna, Axel, Riyan, Samy, Valentin — and the challenge sponsors. Ideas taken from the team project and redone my way are marked 👥 in `FONCTIONNALITES.md`.

MIT License — Corinne Bergès, 2026.
