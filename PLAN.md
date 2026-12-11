# Plumbline: Prototype Plan

*Working name. Finalized after an LLM Council review, 2026-12-10. Updated 2026-12-10 to match the app as built (FastAPI and a web page instead of Gradio) and to set the order of the next work.*

## What we're building

A tool that takes a phone video of one gym lift, tracks the body with Google MediaPipe, and returns:

1. **An annotated video:** skeleton lines, live joint angles, green/red lines per check, and a footer with rep count, tempo, depth and lockout. The look follows reference image 5.
2. **A per-rep table:** depth, lockout, lowering time, rising time, and how much each rep drifts from your own best rep.
3. **Plain-language feedback:** the worst rep, what went wrong, and one cue to fix it.

The value is **numbers you can trust**. The overlay and the AI wording sit on top of those numbers.

---

## Core design choices (the council recommends these; each one is yours to veto)

| Choice | Why |
|---|---|
| **One lift first: dumbbell RDL, side view only.** | Your references already cover it. Every exercise is still the goal; each lift gets added as one YAML file. This changes the order, not the scope. |
| **The user picks the lift in v1.** Auto-detection comes later. | Detection is a separate hard problem and isn't needed to prove the measurements work. |
| **The reference "ghost" is your own best rep, not a generic ideal.** | It keeps the blue-shadow look from image 5. A generic ideal is wrong for many bodies, because correct depth depends on limb lengths and mobility. Fatigue drift (reps 7–9 vs reps 1–3) is personal and measurable, and almost nobody shows it well. |
| **Camera distance and height are handled by normalizing lengths by body-segment length.** | This answers your concern: pixel lengths change with camera distance, but "wrist 5% of leg length in front of mid-foot" doesn't. Angles and tempo don't depend on scale at all. **Later add-on:** approximate centimetres from an optional "your height" input. |
| **Code decides, the LLM only words it.** | Rules on measured numbers decide pass or fail. The LLM only rewrites the JSON results as friendly sentences, never judges form, and is optional (a template is the fallback). Free models invent biomechanics. |
| **The LLM never sees video.** Only the metrics JSON is sent. | Cheap, and private (no bodies or bystanders leave the machine). |
| **Each exercise is a config file.** | Adding the squat later means writing a new YAML, not new code. This also opens the door to open-source contributors. |

---

## Architecture

```
video.mp4
   │
   ▼
[pose.py]      MediaPipe Pose Landmarker (Tasks API, VIDEO mode)
               → 33 landmarks per frame + real per-frame timestamps, optional crop
   │
   ▼
[metrics.py]   joint angles (hip, knee, shin, torso vs vertical, head vs torso)
               → smoothing → rep segmentation → per-rep bottom/top values and tempo
               → no clear reps: judge each segment at its deepest point instead
   │
   ▼
[rules.py]     reads exercises/<lift>.yaml → pass/fail per check per rep, drift vs best rep
   │
   ├──► [render.py]    OpenCV overlay → annotated.mp4 (green/red lines, angles, footer)
   └──► [feedback.py]  findings → (template | OpenRouter LLM) → short coach notes
   │
   ▼
[cli.py]       analyze(): runs the steps, writes report.json + annotated.mp4 + feedback.txt
   │
   ▼
[server.py]    FastAPI: upload, background jobs, results, settings, language suggestion
[web/]         the page: filming guide → upload → progress → results, recent sets, settings
```

Supporting modules: `settings.py` (saved OpenRouter key and model list), `i18n.py` and `web/i18n.js` (English and Polish).

### Folder layout

```
plumbline/
  plumbline/
    pose.py          # video → landmarks (with timestamps)
    metrics.py       # landmarks → angle series → reps → per-rep metrics
    rules.py         # metrics + exercise config → findings, drift
    render.py        # draws the overlay video
    feedback.py      # template text, optional LLM wording
    settings.py      # OpenRouter key and models (settings.json, gitignored)
    i18n.py          # languages for notes, errors and the video overlay
  exercises/
    rdl.yaml         # metrics, thresholds, texts, Polish texts
  eval/
    clips/           # test videos (gitignored)
    labels.csv       # hand labels: expected verdict and faults per clip
    run_eval.py      # scores the pipeline → eval/results.md
  web/               # index.html, app.js, body.js, i18n.js, styles.css
  tests/             # offline unit tests (no key, no network)
  server.py          # web app
  cli.py             # python cli.py video.mp4 --lift rdl
  models/            # pose_landmarker_heavy.task (downloaded)
  requirements.txt
  README.md
```

### Example `exercises/rdl.yaml` (one check)

```yaml
name: Romanian Deadlift (RDL)
view: side
hinge_min_torso_deg: 30          # below this lean the lifter is standing: don't judge yet
checks:
  knee_soft_not_squat:
    label: Soft knees, not a squat
    short: Knees bending too much
    metric: knee                 # hip-knee-ankle angle
    phase: bottom
    min: 110                     # good RDLs measured 120-134 deg, squatty ones 91-95 deg
    line: thigh                  # overlay line that turns red when this fails
    fault: "Knees bend too much, so the RDL turns into a squat."
    cue: "Push your hips back instead of bending your knees."
    i18n:
      pl: { label: ..., short: ..., fault: ..., cue: ... }
```

The real file has five checks: soft knees, shins vertical, weight close, neck in line, full lockout.

*The thresholds are starting guesses. Tune them against your labeled clips.*

---

## Gotchas the council caught (build these in from day 1)

- **Variable frame rate.** Phone videos often have uneven frame timing. Use each frame's real timestamp, never frame_index / fps. Try OpenCV's `CAP_PROP_POS_MSEC` first. If it looks wrong on a real phone clip, read the timestamps with PyAV or `ffprobe`. **Verify this on your first clip.**
- **Rotation metadata.** Phones often save portrait video as landscape with a rotation flag. Recent OpenCV builds may already apply that flag, so check the orientation of the first decoded frame before adding your own rotation, or you could rotate twice.
- **MediaPipe tracks people, not equipment.** "Dumbbell over foot" uses the **wrist** as a stand-in for the dumbbell. That works for dumbbell and barbell holds.
- **Crowded gyms.** The tracker can lock onto a bystander. Track the largest and most central person, and warn if the tracked body jumps.
- **Wrong camera angle.** Estimate whether the clip is side-on (from shoulder width relative to torso length) and whether the whole body is in frame. If not, say so instead of showing confident wrong numbers.
- **Low confidence means no verdict.** When landmark visibility is low, show "couldn't see your hip clearly on rep 4" rather than a red line.
- **Privacy.** Everything runs locally. Only the metrics JSON goes to the LLM, never the video. Don't put other people's footage in the public repo.

---

## Milestones

### Already built
- [x] `cli.py`: video in, then `annotated.mp4`, a per-rep report and coach notes out.
- [x] Coach notes through the OpenRouter LLM, which sees only the findings. A template is the fallback, with the reason shown (no key, key rejected, no credits, model not found, rate limit, offline).
- [x] Web app (FastAPI and a plain web page instead of Gradio): filming guide, upload, crop to part of the video, progress, results, recent sets.
- [x] Settings: your own OpenRouter key and model list, saved on this computer.
- [x] English and Polish, with a country-based suggestion that asks before switching.
- [x] `eval/run_eval.py` and offline unit tests.

### Milestone 1: "It measures my RDL correctly" ← next
The four labelled clips so far are creators' clips, not yours. On two of them (`a_side_*`) the legs are hidden behind the plate, so the app correctly declined to judge. That leaves **two judged clips**, which is not evidence yet.
- [ ] **You:** record **10 side-view dumbbell RDL clips**: 5 clean, 5 with deliberate faults (knees too bent, lockout cut short, head dropped, dumbbells drifting forward, stopping short at the bottom). Whole body in frame, nothing in front of the legs.
- [ ] **You:** record **one set from 3 phone positions** (side-on, 20° off, 40° off).
- [ ] Label them in `eval/labels.csv`, including hand-timed tempo for a few reps.
- [ ] Split the clips: tune thresholds on 6 (the **tuning set**), score on the other 4 (the **test set**). Report both numbers.
- [ ] `eval/run_eval.py` passes:
  - [ ] rep count is correct on 10/10 clips
  - [ ] every deliberate fault is flagged, with no false flags on the clean clips
  - [ ] tempo is within ±0.3 s of hand-timed values
- [ ] Measure how much the 20° and 40° positions change the readings, and warn in the app when a clip looks off-angle.
- [ ] Add the accuracy table and the camera-angle result to the README.
- [ ] Try the AI wording with a real key in both languages and keep the results that read well.

### Milestone 2: "Someone else can use it"
- [x] Results view: a still of the worst rep at its bottom; click it, or any table row, to jump there in the video.
- [x] Per-rep drift charts (hinge depth and lowering time) against the best of the first three reps.
- [x] Best rep drawn as a semi-transparent blue "ghost" over every other rep, matched by how far the hinge has gone (not by time, so a pause at the top doesn't throw it off) and anchored at the ankle.
- [x] Filming guide with a drawing (phone at hip height, side-on, whole body in frame).
- [ ] **Held-out test:** 5–10 clips from friends or gym mates (with their permission). Report the accuracy on those separately.
- [ ] README GIF.

### Milestone 3: "It generalizes"
- [x] Squat, conventional deadlift and bench press added as `exercises/squat.yaml`, `deadlift.yaml`, `bench.yaml`. Each YAML now picks its rep signal (valley or, for the deadlift, peak), visible joints, judging gate, overlay lines, angle tags, ghost anchor, table columns and drift measures. Tested on generated stick-figure tracks (`tests/test_lifts.py`); the RDL gives identical results to before on the eval and the 8-rep set.
- [x] Sumo deadlift added as its own lift (`exercises/sumo.yaml`); the existing deadlift is now "Conventional Deadlift" (id unchanged). Conventional shows a soft note when the start looks sumo-upright.
- [x] Bench is filmed from the foot end or at 45° instead of side on. The camera angle is detected from the video (`plumbline/view.py`: shoulder width against arm length) and each angle runs only the checks it can see; the foot-end view adds elbow flare, grip width and bar tilt, measured on both arms. Side-on bench clips still work with the old checks.
- [ ] **Tune the new lifts:** 3+ labelled side-on clips each of squat, conventional and sumo deadlift, and bench from the foot end and at 45° (good and faulty; this also tunes the angle boundaries in `view.py`), add them to `eval/labels.csv`, adjust the limits, then set `tuned: true` in the YAML.
- [ ] Add one front-view check (knees caving in or a lateral hip shift, as in reference image 2).
- [ ] Run the unit tests and eval in CI (GitHub Actions) so threshold changes can't quietly break accuracy.

### Later (parked, not cut)
Automatic exercise detection · approximate centimetres from your height · session history and progress per lift · velocity loss as a "stop the set" signal · a review mode for coaches · more lifts via YAML · more languages · training plans by goal (bodybuilding, powerlifting, hybrid, HIIT, running, mobility) · subscription. **None of these start until Milestone 2's accuracy numbers hold up on other people's clips.**

---

## Tech stack

- Python 3.11 (venv in `../.venv`)
- `mediapipe` (Pose Landmarker Tasks API, `pose_landmarker_heavy.task`), `opencv-python`, `numpy`, `scipy`, `pyyaml`
- `fastapi`, `uvicorn`, `python-multipart` for the web app; plain HTML, CSS and JavaScript for the page
- `requests` to OpenRouter for optional wording. Default model `meta/muse-ember-1.1:free`; users can add their own in Settings.

## Open questions for you

1. Is reference image 5 (the Polish-labelled RDL overlay) something you already built, or someone else's?
2. When can you record the 10 RDL clips and the 3-angle set? Milestone 1 waits on them.
3. Will there be a public demo? If so, decide where it's hosted, since the app now runs as a FastAPI server rather than a Gradio Space.
