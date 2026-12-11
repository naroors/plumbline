# Plumbline

Plumbline watches a video of you lifting and tells you what to fix. You film a set, upload it, and get back the same video with your skeleton drawn over it, a joint angle readout, a rep by rep table, and one cue for your next set.

It knows five lifts: the Romanian deadlift (RDL), the barbell back squat, the conventional deadlift and the sumo deadlift, all filmed side on, and the flat bench press, filmed from the foot end of the bench or at 45°. You pick the lift; it doesn't guess it. Only the RDL has been checked against labelled clips. The other four use first-guess limits and say so on the results screen (see [How accurate is it?](#how-accurate-is-it)).

## How it works

The rule behind the whole project: code decides what's wrong, and AI only helps say it. A language model never looks at your video and never judges your form. It gets a short list of faults the code already found and turns them into friendlier sentences. With no API key, Plumbline writes the feedback from templates and works the same.

A video goes through four steps.

1. Tracking. Google MediaPipe's pose model (`pose_landmarker_heavy`) finds 33 body points in every frame. Plumbline uses the real frame timestamps, picks whichever side of your body faces the camera (for the bench filmed from the foot end it measures both arms), and spots hard cuts so it never measures across an edit in a compilation clip.
2. Measuring. From those points it works out angles over time: hip, knee, shin lean, how far the weight drifts in front of your mid-foot, and how your neck sits against your back. It smooths each signal and splits the set into reps. Each lift says which angle counts its reps: the hip angle for the RDL and both deadlifts, the knee for the squat, and for the bench how high the wrists are above the shoulders (the elbow angle on older side-on clips). Deadlift reps (conventional and sumo) start on the floor, so they are counted by their lockouts. Each rep gets a depth, a lowering time and a rising time.
   For the bench, the camera angle is worked out from the video first. A straight arm pointing up looks the same length from any level camera, so it serves as the yardstick: the two shoulders look far apart from the foot end, closer at 45° and on top of each other side on. Each angle runs only the checks it can see: from the foot end, depth, lockout, grip width, elbow flare and a tilting bar; at 45°, depth, wrists over elbows and lockout; side on (still accepted, no longer recommended), the original elbow-angle checks. The results screen says which angle it found.
3. Checking. Each rep is compared against the rules in that lift's file in [`exercises/`](exercises/). If a joint was hidden or tracked with low confidence, that check is marked "can't judge" instead of guessed.
4. Explaining. The failed checks are ranked by how many reps they showed up in, and the worst one becomes your cue. The annotated video draws each body line green when its check passes and red when it fails.

The results screen also shows:

- **Your worst rep:** a still at the bottom of the rep with the most failed checks. Click it to jump there in the video. Rows in the rep table jump to their rep too.
- **Drift against your best rep:** with three or more reps, the best of the first three becomes your reference: the deepest one for the RDL and squat, the fastest one up for the deadlifts and bench. Small charts show each rep's depth and timing against it, and reps that lose depth or change speed by 35% are marked in red.
- **A ghost of your best rep:** in the video, that reference rep is drawn in translucent blue over every other rep, at the same point of the movement, so you can see where a later rep falls short. It is pinned at your ankle (at your hip for the deadlifts, at your shoulder for the bench).
- **A coach chat:** ask about the set, your weak points, possible mobility causes, or a plan to fix them. The AI gets that set's measurements (never the video) and keeps measured facts apart from general coaching advice. It asks about your goal, experience, schedule, equipment and any pain before writing a detailed plan. Needs an OpenRouter key.

## What it checks on an RDL

| Check | What gets measured | Passes when |
|---|---|---|
| Soft knees, not a squat | hip, knee and ankle angle at the bottom | 110° or more |
| Shins stay vertical | shin lean from vertical at the bottom | 15° or less |
| Weight stays close | how far the wrist sits ahead of mid-foot, divided by leg length | 0.18 or less |
| Neck in line with back | neck bend compared with the torso | 35° or less |
| Full lockout | hip angle at the top of each rep | 160° or more |

## What it checks on the other lifts

These limits are first guesses from common coaching standards. No labelled clips of these lifts have been run yet, so expect some wrong calls until they are tuned.

| Lift | Check | Passes when |
|---|---|---|
| Back squat | hips reach knee height | hip no more than 0.1 thigh-lengths above the knee |
| | chest stays up | torso 55° or less from vertical at the bottom |
| | bar over mid-foot | wrist within 0.25 leg-lengths of mid-foot |
| | heels stay down | heel lift under 0.35 of foot length |
| | full lockout | hips and knees 160° or more at the top |
| Conventional deadlift | bar over mid-foot at the start | wrist within 0.18 leg-lengths of mid-foot |
| | shoulders over the bar | shoulder not behind the wrist |
| | hips at a sensible height | knee angle 80° to 155° at the start |
| | neck in line with back | 40° or less |
| | full lockout | hips and knees 160° or more at the top |
| Sumo deadlift | chest up at the start | torso 55° or less from vertical |
| | bar over mid-foot at the start | wrist within 0.3 leg-lengths of mid-foot |
| | shoulders over the bar | shoulder no more than 0.12 leg-lengths behind the wrist |
| | neck in line with back | 40° or less |
| | full lockout | hips and knees 160° or more at the top |
| Bench press | bar comes down to the chest | elbow 105° or less at the bottom |
| | forearms vertical at the bottom | 25° or less from vertical |
| | full lockout | elbow 155° or more at the top |
| | bar over the shoulder at the top | wrist within half an upper-arm length of the shoulder |

Each lift is one YAML file: how reps are counted, which joints must be visible, the checks and limits, the table columns, the drift measures, and the Polish text. Adding a lift means writing a new file. The Python stays the same.

## How accurate is it?

So far it has only been tested on four clips:

| clip | lift | expected | got | faults found | correct? |
|---|---|---|---|---|---|
| b_left | rdl | bad | bad | knee_soft_not_squat, shin_vertical | yes |
| b_right | rdl | good | good | none | yes |
| a_side_left | rdl | bad | can't judge | none | abstained |
| a_side_right | rdl | good | can't judge | none | abstained |

These are RDL clips; the squat, both deadlifts and the bench have no labelled clips yet. Their limits are untuned and the results screen says so.

It got both clips it judged right. It refused the other two because a barbell plate hid the legs. Take this with a big grain of salt: I tuned the knee threshold on these same clips, so the real accuracy is unknown until it runs on footage it has never seen.

## Known limits

- Apart from the bench, it only works from the side. Front view faults like knees caving in or a hip shift aren't supported.
- It can't see a rounded back. MediaPipe gives shoulder and hip points but nothing along the spine.
- On the squat it can't see knees caving in: that doesn't show from the side, so it isn't checked.
- Bench: elbow flare, grip width and a tilting bar are only checked from the foot end. From there, a lockout where the elbows bend towards your feet can be missed, because that bend points straight at the camera, and if the phone isn't in line with the bench, elbows that really are flared can read lower than they are (a clean set still reads right). The angle detection and all bench limits are first guesses and haven't been tried on a real foot-end or 45° clip yet.
- Sumo vs conventional: you choose the style. From the side, a sumo stance makes the legs point partly at the camera, so knee and shin angles at the start aren't checked for sumo and its bar limits are looser. If a "conventional" set starts unusually upright, the results suggest it may have been sumo, as a note only.
- The bench needs the phone level, a little above bench height, with both arms and shoulders in view.
- Angles change if the phone isn't square to your side (bench: if it isn't level).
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

In the web app, open **Settings** (top right). Paste your OpenRouter API key, add any OpenRouter model IDs you want (like `openai/gpt-4o-mini`), and pick one. Changes apply to your next set, with no restart. They're saved in `settings.json` next to `server.py`, which git ignores, and the full key is never sent back to the browser. The command line uses the same settings.

You can still put the key in a `.env` file next to `server.py` instead:

```
OPENROUTER_API_KEY=your-key
```

A key or model saved in Settings wins over `.env`. The default model is `meta/muse-ember-1.1:free`; `PLUMBLINE_MODEL` in `.env` changes it when no model is picked in Settings.

### Languages

The app is in English and Polish. On first visit it looks up which country your internet connection is in. If that country has a translation (Poland → Polish), it asks whether you're from there before switching, because you might be travelling or on a VPN. Your answer is remembered in the browser and the lookup isn't repeated. You can change the language any time under **Settings**.

The language applies to the page, the coach notes, the AI wording and the text drawn on the annotated video. Template notes are rebuilt in whatever language you're using. AI-written notes and the annotated video are made once, when a set is analyzed, so they keep the language they were made in. On the command line, pass `--lang pl`.

To add a language: a block in `web/i18n.js`, a block in `plumbline/i18n.py` (with its country in `COUNTRY_LANG`), and an `i18n:` block for each check in `exercises/*.yaml`.

## Privacy

Everything runs on your own computer. Uploads go to `uploads/` and results to `out/`, and git ignores both. When AI wording is on, only the measured numbers and fault names go to OpenRouter. The video never leaves your machine.

The coach chat under each result works the same way: your messages, the chat so far, and that set's measured numbers go to OpenRouter (no video, no file names). The chat is saved as `chat.json` in the set's folder under `out/jobs/`, and Clear chat deletes it.

On first visit the server asks `api.country.is` (or `ipapi.co` as a fallback) which country this computer's internet address is in, to suggest a language. That service sees your IP address. Only the two-letter country code is kept, in memory, and nothing is asked again once you've picked a language. To turn the lookup off completely, set `PLUMBLINE_COUNTRY_LOOKUP=off` in `.env`.

## Filming tips

Put the phone on the floor or a bench, side on, at about hip height. For the bench press, put it at the foot end of the bench facing you (or 45° off to one side), a little above bench height so your knees don't hide your shoulders. Get your whole body in frame, use decent light, and make sure nobody walks between you and the camera.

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
  settings.py       saved OpenRouter key and model list (settings.json)
  i18n.py           languages for feedback, errors and the video overlay
web/i18n.js         page text in each language, country question
  render.py         annotated overlay video
exercises/*.yaml    one file per lift: reps, checks, limits, table columns, Polish text
eval/               labels and the accuracy script (test clips not included)
PLAN.md             roadmap
```

`eval/run_eval.py` regenerates the accuracy table (`eval/run_eval.py squat` scores only one lift; `labels.csv` has a `lift` column), but it needs the test clips in `eval/clips/`. Those aren't in the repo because they're other people's videos.

## Tests

```
..\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

They fake OpenRouter and the country services, so they run offline and need no key.
