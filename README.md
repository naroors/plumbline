# Plumbline

Plumbline watches a video of you lifting and tells you what to fix. You film a set from the side, upload it, and get back the same video with your skeleton drawn over it, a joint angle readout, a rep by rep table, and one cue for your next set.

Right now it knows one lift: the Romanian deadlift (dumbbell or barbell), filmed side on.

## How it works

The rule behind the whole project: code decides what's wrong, and AI only helps say it. A language model never looks at your video and never judges your form. It gets a short list of faults the code already found and turns them into friendlier sentences. With no API key, Plumbline writes the feedback from templates and works the same.

A video goes through four steps.

1. Tracking. Google MediaPipe's pose model (`pose_landmarker_heavy`) finds 33 body points in every frame. Plumbline uses the real frame timestamps, picks whichever side of your body faces the camera, and spots hard cuts so it never measures across an edit in a compilation clip.
2. Measuring. From those points it works out angles over time: hip, knee, shin lean, how far the weight drifts in front of your mid-foot, and how your neck sits against your back. It smooths each signal and splits the set into reps by finding each hinge down and back up. Each rep gets a depth, a lowering time and a rising time.
3. Checking. Each rep is compared against the rules in [`exercises/rdl.yaml`](exercises/rdl.yaml). If a joint was hidden or tracked with low confidence, that check is marked "can't judge" instead of guessed.
4. Explaining. The failed checks are ranked by how many reps they showed up in, and the worst one becomes your cue. The annotated video draws each body line green when its check passes and red when it fails.

## What it checks on an RDL

| Check | What gets measured | Passes when |
|---|---|---|
| Soft knees, not a squat | hip, knee and ankle angle at the bottom | 110° or more |
| Shins stay vertical | shin lean from vertical at the bottom | 15° or less |
| Weight stays close | how far the wrist sits ahead of mid-foot, divided by leg length | 0.18 or less |
| Neck in line with back | neck bend compared with the torso | 35° or less |
| Full lockout | hip angle at the top of each rep | 160° or more |

The thresholds live in YAML, so adding a lift means writing a new YAML file. The Python stays the same.

## How accurate is it?

So far it has only been tested on four clips:

| clip | expected | got | faults found | correct? |
|---|---|---|---|---|
| b_left | bad | bad | knee_soft_not_squat, shin_vertical | yes |
| b_right | good | good | none | yes |
| a_side_left | bad | can't judge | none | abstained |
| a_side_right | good | can't judge | none | abstained |

It got both clips it judged right. It refused the other two because a barbell plate hid the legs. Take this with a big grain of salt: I tuned the knee threshold on these same clips, so the real accuracy is unknown until it runs on footage it has never seen.

## Known limits

- It only works from the side. Front view faults like knees caving in or a hip shift aren't supported.
- It can't see a rounded back. MediaPipe gives shoulder and hip points but nothing along the spine.
- Angles change if the phone isn't square to your side.
- If plates or equipment hide your joints, it abstains.

## Running it

You need Python 3.11. Keep the virtual environment one folder up, because MediaPipe breaks on long Windows paths.

```powershell
uv venv --python 3.11 ..\.venv
uv pip install --python ..\.venv\Scripts\python.exe -r requirements.txt
curl -L -o models/pose_landmarker_heavy.task https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_heavy/float16/latest/pose_landmarker_heavy.task
```

The model file is about 30 MB and isn't in the repo, so the `curl` line is required.

### Web app

```powershell
..\.venv\Scripts\python.exe server.py
```

Open http://127.0.0.1:8000, upload a video, and watch it work through the four steps. You get the annotated video, the main fix, each check, and the rep table. If the video is a split screen, you can analyse just the left or right half.

### Command line

```powershell
..\.venv\Scripts\python.exe cli.py my_rdl.mp4 --lift rdl --out out/my_rdl
```

Add `--crop x,y,w,h` (as fractions of the frame) to analyse one panel of a split screen video, or `--no-llm` to skip the AI wording. Each run writes `annotated.mp4`, `report.json` with every measurement, and `feedback.txt`.

### AI wording (optional)

Make a `.env` file next to `server.py`:

```
OPENROUTER_API_KEY=your-key
```

Then restart the server. The default model is `meta/muse-ember-1.1:free`; set `PLUMBLINE_MODEL` to use another one. Your key stays in `.env`, which git ignores, and is never committed.

## Privacy

Everything runs on your own computer. Uploads go to `uploads/` and results to `out/`, and git ignores both. When AI wording is on, only the measured numbers and fault names go to OpenRouter. The video never leaves your machine.

## Filming tips

Put the phone on the floor or a bench, side on, at about hip height. Get your whole body in frame, use decent light, and make sure nobody walks between you and the camera.

## Project layout

```
cli.py              command line entry point
server.py           FastAPI backend for the web app
web/                frontend (HTML, CSS, JS)
plumbline/
  pose.py           video -> MediaPipe landmarks, cut detection
  metrics.py        landmarks -> angles, reps, per rep measurements
  rules.py          YAML rules -> pass / fail / can't judge
  feedback.py       findings -> template text or LLM wording
  render.py         annotated overlay video
exercises/rdl.yaml  checks and thresholds for the RDL
eval/               labels and the accuracy script (test clips not included)
PLAN.md             roadmap
```

`eval/run_eval.py` regenerates the accuracy table, but it needs the test clips in `eval/clips/`. Those aren't in the repo because they're other people's videos.
