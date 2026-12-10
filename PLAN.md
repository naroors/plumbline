# Plumbline: Prototype Plan

*Working name. Finalized after an LLM Council review, 2026-12-10.*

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
[pose.py]     MediaPipe Pose Landmarker (Tasks API, VIDEO mode)
              → 33 landmarks per frame + REAL per-frame timestamps
   │
   ▼
[metrics.py]  joint angles (hip, knee, torso vs vertical, head vs torso)
              → smoothing (Savitzky–Golay) → rep segmentation (find_peaks on hip angle)
              → per-rep: depth, lockout, eccentric/concentric time, wrist-over-midfoot, drift vs best rep
   │
   ▼
[rules.py]    reads exercises/rdl.yaml → pass/fail + severity per check per rep
   │
   ├──► [render.py]    OpenCV overlay → annotated.mp4 (green/red lines, angles, footer)
   ├──► [report.py]    per-rep table (CSV/JSON) + worst rep + top 1 issue
   └──► [feedback.py]  metrics JSON → (template | OpenRouter LLM) → 2–3 sentences
   │
   ▼
[app.py]      Gradio UI: filming guide → upload → choose lift → results
```

### Folder layout

```
plumbline/
  plumbline/
    pose.py          # video → landmarks.json (with timestamps)
    metrics.py       # landmarks → angle series → reps → per-rep metrics
    rules.py         # metrics + exercise config → findings
    render.py        # draws the overlay video
    report.py        # table + summary
    feedback.py      # template text, optional LLM wording
    view_check.py    # warns if the clip isn't side-on / full body
  exercises/
    rdl.yaml         # joints, phase signal, thresholds, cue texts
  eval/
    clips/           # your test videos (gitignored)
    labels.csv       # hand labels: rep boundaries, faults
    run_eval.py      # scores the pipeline → accuracy table for README
  app.py             # Gradio app
  cli.py             # python cli.py video.mp4 --lift rdl
  models/            # pose_landmarker_heavy.task (downloaded)
  requirements.txt
  README.md
```

### Example `exercises/rdl.yaml`

```yaml
name: Dumbbell Romanian Deadlift
view: side
phase_signal: hip_angle        # reps = valleys in hip angle
checks:
  lockout:
    metric: hip_angle_top
    pass_if: ">= 165"
    cue: "Stand all the way up: squeeze your glutes at the top."
  knee_bend:
    metric: knee_angle_bottom
    pass_if: ">= 110"                    # tuned: good reps 120-134 deg, squatty reps 91-95 deg
    cue: "Keep a soft knee: this is a hinge, not a squat."
  load_over_midfoot:
    metric: wrist_x_offset_from_midfoot   # wrist stands in for the dumbbell
    pass_if: "abs <= 0.08"                # as a fraction of leg length
    cue: "Keep the dumbbells sliding down your legs."
  head_neutral:
    metric: head_vs_torso_angle
    pass_if: "<= 20"
    cue: "Keep your neck in line with your back: look at the floor ahead."
drift:
  compare_to: best_of_first_3
  flag_if_depth_loss_deg: 10
  flag_if_tempo_change_pct: 30
```

*The thresholds are starting guesses. Tune them against your labeled clips.*

---

## Gotchas the council caught (build these in from day 1)

- **Variable frame rate.** Phone videos often have uneven frame timing. Use each frame's real timestamp, never frame_index / fps. Try OpenCV's `CAP_PROP_POS_MSEC` first. If it looks wrong on a real phone clip, read the timestamps with PyAV or `ffprobe`. **Verify this on your first clip.**
- **Rotation metadata.** Phones often save portrait video as landscape with a rotation flag. Recent OpenCV builds may already apply that flag, so check the orientation of the first decoded frame before adding your own rotation, or you could rotate twice.
- **MediaPipe tracks people, not equipment.** "Dumbbell over foot" uses the **wrist** as a stand-in for the dumbbell. That works for dumbbell and barbell holds.
- **Crowded gyms.** The tracker can lock onto a bystander. Track the largest and most central person, and warn if the tracked body jumps.
- **Wrong camera angle.** `view_check.py` estimates whether the clip is side-on (from shoulder width relative to torso length) and whether the whole body is in frame. If not, it says so instead of showing confident wrong numbers.
- **Low confidence means no verdict.** When landmark visibility is low, show "couldn't see your hip clearly on rep 4" rather than a red line.
- **Privacy.** Everything runs locally. Only the metrics JSON goes to the LLM, never the video. Don't put other people's footage in the public repo.

---

## Milestones

### Milestone 1: "It measures my RDL correctly" (≈ 2 weekends)
- [ ] Record **10 side-view dumbbell RDL clips**: 5 clean, 5 with deliberate faults (knees too bent, lockout cut short, head dropped, dumbbells drifting forward, stopping short at the bottom).
- [ ] Record **one set from 3 phone positions** (side-on, 20° off, 40° off) to measure how much camera angle changes the numbers.
- [ ] Get `cli.py` working: video in, then `annotated.mp4` plus a per-rep table plus feedback out.
- [ ] Feedback goes through the **OpenRouter LLM**, which gets only the metrics JSON and rewrites the findings in plain words. If the API is down or no key is set, it falls back to the template.
- [ ] Split the clips: tune thresholds on 6 of them (the **tuning set**) and score on the other 4 (the **test set**). Report both numbers.
- [ ] `eval/run_eval.py` passes:
  - [ ] rep count is correct on 10/10 clips
  - [ ] every deliberate fault is flagged, with no false flags on the clean clips
  - [ ] tempo is within ±0.3 s of hand-timed values
- [ ] Add the accuracy table and the camera-angle sensitivity result to the README.

### Milestone 2: "Someone else can use it"
- [ ] Gradio app with a **filming guide shown before upload** (picture: phone on the floor, side-on, whole body in frame).
- [ ] Results view: annotated video, worst rep frozen with a single red line, one cue, and the per-rep drift chart.
- [ ] Best rep drawn as a semi-transparent "ghost" skeleton over the current rep, matching image 5's blue shadow.
- [ ] **Held-out test:** 5–10 clips from friends or gym mates (with their permission). Report the accuracy on those separately.
- [ ] README GIF.

### Milestone 3: "It generalizes"
- [ ] Add a squat by writing `exercises/squat.yaml` plus any new metrics it needs.
- [ ] Add one front-view check (knees caving in or a lateral hip shift, as in reference image 2).
- [ ] Run eval in CI (GitHub Actions) so threshold changes can't quietly break accuracy.

### Later (parked, not cut)
Automatic exercise detection · approximate centimetres from your height · session history and progress per lift · velocity loss as a "stop the set" signal · a review mode for coaches · more lifts via YAML · training plans by goal (bodybuilding, powerlifting, hybrid, HIIT, running, mobility) · subscription. **None of these start until Milestone 2's accuracy numbers hold up on other people's clips.**

---

## Tech stack

- Python 3.11 or 3.12 (check which versions the current `mediapipe` wheels support)
- `mediapipe` (Pose Landmarker Tasks API, `pose_landmarker_heavy.task`), `opencv-python`, `numpy`, `scipy`, `pyyaml`
- `gradio` for the UI (free hosting on Hugging Face Spaces later, using only your own demo clips)
- `requests` or the `openai` SDK pointed at OpenRouter for optional wording. **Model: still to be confirmed** (the user mentioned "Met Muse"; check the exact ID on openrouter.ai).

## Open questions for you

1. The exact OpenRouter model ID you want to use.
1b. Is reference image 5 (the Polish-labelled RDL overlay) something you already built, or someone else's? If it's yours, we build on that code.
2. Can you film yourself doing RDLs this week (10 clips, side view)? That footage is the test set.
3. Python and Gradio to start, or do you want a web app (JS) from day one? The council recommends Python first.
