# Gait Kinematics Filtering: User Guide

Script: `optimized_excel_filtering_v2.py`

## About this guide

This guide explains how to run the filtering algorithm, what each of its steps does and why, and how to read its results and log file.

**In short:** the filtering algorithm takes each tracked session (`*_out_processed.xlsx`) and:

1. keeps only the part of the video where the animal is fully visible and walking;
2. removes positions that the tracking software got wrong;
3. recalculates every measurement from the cleaned positions;
4. expresses heights relative to the floor (or, on the beam, relative to the beam surface);
5. saves the results, quality-control values and summary statistics in a new file (`*_filtered.xlsx`).

Anything unusual is written to a log file (see "Understanding the log file").

---

## Part 1: Running the filtering algorithm

### 1.1 What you need

- **Input files:** Excel files (`.xlsx`) that each contain a **Positions (used)** sheet and a **Kinematics** sheet. Put all files of one batch in one folder.
- **Python packages:** install them once with `pip install -r requirements.txt` (the script needs pandas, numpy, scipy and python-calamine; xlsxwriter or openpyxl is used to write the output).

The script ignores files that end in `_filtered.xlsx` (earlier results) and temporary Excel files that start with `~$`.

### 1.2 Start the script

Run:

```
python optimized_excel_filtering_v2.py
```

You can press **Ctrl+C** at any time to stop.

### 1.3 Answer the questions

The script asks the following questions, in this order. **Use the same answers for every file you plan to compare**, because several results (for example, the trial duration) depend on them.

| # | Question | What it means | Recommended answer |
|---|---|---|---|
| 1 | Which folder has your .xlsx files? | The input folder | — |
| 2 | Which folder you wish to place your filtered files? | The output folder. Press Enter to use the input folder | — |
| 3 | Cutoff starts where (0-3)? | The body part whose appearance marks the start of the trial: `0` tail tip, `1` tail center, `2` tail base, `3` both hind paws (Step 1) | `0` (tail tip) |
| 4 | Animal species | `0` mouse (*Mus*), `1` spiny mouse (*Acomys*). Also sets species-specific limits (Steps 4 and 8) | As applicable |
| 5 | Experiment type | `groundwalk` (footprint), `gridwalk`, `beamwalk` or `swimming` | As applicable |
| 6 | Old or New settings? | Which version of the recording setup was used (`old` or `new`) | As applicable |
| 7 | Apply hind paw height cutoff? | Whether height measurements stop once the right hind toe passes the cutoff position (Step 6) | `yes` |
| 8 | Floor reference | `auto`: floor (or beam) level measured in each session; `fixed`: predefined values (Step 7). Press Enter for `auto` | `auto` (Enter) |
| 9 | Paw swing speed threshold | Paw speed (m/s) above which the paw counts as moving (Step 8). Press Enter for the default of the chosen test; `0` keeps every frame | Default (Enter) |

If an answer is not valid, the script explains why and asks again.

### 1.4 While it runs

The files are processed in parallel. Each file prints one line:

- `Processed file …`: done without warnings. The line ends with the floor (or beam) values found.
- `[WARN] … Processed with warnings`: done, but the log has messages about this file.
- `Skipped file … (Already exists)`: a `*_filtered.xlsx` file for this session is already in the output folder. **Delete it first if you want the session processed again.**
- `[ERROR] …`: the file could not be processed. The full error is in the log.

At the end, a summary shows how many files were processed, skipped, failed and had warnings, and where the log file is.

---

## Part 2: What the filtering algorithm does, step by step

| Step | What it does |
|---|---|
| 1 | Finds when the trial starts |
| 2 | Finds when the trial ends |
| 3 | Removes "frozen" (placeholder) positions |
| 4 | Removes physically impossible positions |
| 5 | Recalculates all measurements from the cleaned positions |
| 6 | Limits height measurements to the first part of the walkway |
| 7 | Measures heights relative to the floor or the beam |
| 8 | Keeps paw speed and acceleration only while the paw is moving |
| 9 | Adds quality-control values |
| 10 | Calculates summary statistics and saves the results |

### Step 1: Find when the trial starts

**What happens:** the trial starts at the first frame in which the chosen starting point (by default the tail tip) has moved at least **5 mm** from its position in the first frame of the video. With option `3` (both hind paws), the trial starts as soon as either hind paw has moved 5 mm.

**Why:** the videos are not all cut at the same moment. They usually begin when about half of the tail is visible. The tail tip is the last body part to come into view, so its appearance is the first moment the whole animal is visible and tracked. Before that, the tracking software reports a fixed placeholder position for the tail tip. The moment that position starts to change is the moment the tail tip appears.

The 5 mm margin matters when a recording starts before the animal has entered the walkway, as in the *Acomys* recordings. The placeholder position can then drift by about 1 mm before the animal enters, and this small drift must not be mistaken for the tail tip appearing.

> **Keep the starting point the same for all files.** An earlier starting point (for example, tail center) gives longer trial durations than the tail tip.

### Step 2: Find when the trial ends

**What happens:** the trial ends when the nose leaves the camera's field of view. The end is the **first** of these two moments:

- the nose reaches its exit position (within 1 mm of where it is at the end of the recording); or
- the nose stops being tracked (its position stays exactly the same for 5 frames or more) within 2 cm of the exit position.

**Why:** after the nose has left the frame, the tracking software often continues to report estimated positions for it. If these were treated as real, the trial would appear longer than it was and every measurement would include invalid data. This occurred in approximately one in five footprint and gridwalk sessions and in most beam walk sessions, adding up to 4 seconds of invalid data per session.

During this period, the tracked positions describe physically impossible behaviour: the body appears to shrink to a few millimetres long, its nose moves at over 6 m/s, and its nose ends up behind its hind paws. Left in the data, these positions produce paw accelerations of up to 300 m/s², far beyond what a mouse can achieve.

**Notes:**

- On the beam, the nose is often briefly lost *in the middle* of the crossing (for example, when the beam hides it). These losses do **not** end the trial; only losses within 2 cm of the exit do.
- Sometimes the nose position jumps in the last 1–3 frames of a recording, after the nose has already stopped at the exit. Such a glitch is ignored, so it cannot shift the exit position.
- If more than 0.05 s is cut this way, the log reports it ("Nose left the frame or stopped being tracked at…").

### Step 3: Remove "frozen" positions

**What happens:** whenever a body part's position (both X and Y) stays *exactly* the same from one frame to the next, the repeated frames are treated as missing for that body part. The first frame of the hold is kept, because it is the last real position. If a body part is held from the very first frame of the video, all of those frames are removed, because none of them is real.

**Why:** when the tracking software loses sight of a body part, it does not leave a gap. Instead, it keeps repeating the last position it saw. These repeated values look like real data but are not. In one representative session, the paws "froze" one by one in the last half second of the trial. As a result, step width and step length repeated the same value for up to 50 frames, which distorted the averages and especially the variability (CV) of those measurements.

A real body part, even a paw resting on the floor, always moves very slightly between frames. An exactly repeated position is therefore a reliable sign of lost tracking.

> Steps 1, 2 and the height cutoff time (Step 6) use the original positions, because the start rule relies on the tail tip's placeholder. Everything else (measurements, floor, quality control) uses the cleaned positions.

### Step 4: Remove physically impossible positions

**What happens:** each frame is checked against what a walking animal can physically do. Three **body checks** look at the whole body. A frame fails if:

- the nose is behind one of the hind paws;
- a hind paw is more than 1 cm ahead of the front paw on the same side; or
- the distance from nose to tail base is below 70% or above 130% of that animal's typical (median) body length in the session.

The walking direction is taken from the four paws, so the checks work in both directions.

Two further checks look at **individual body parts**:

- **Jumps:** a body part that moves more than **3 cm** between two consecutive frames (one hundredth of a second) is removed in that frame. For *Acomys* the limit is **4 cm**, because their real, fast steps reach about 3.1 cm per frame.
- **Jitter spikes:** a body part that jumps more than **8 mm** away from its path and comes straight back on the next frame is removed in that frame. The tail is excluded from this check, because it can genuinely whip this fast.

A check is skipped in frames where the body parts it needs are missing.

**Why:** besides freezing, the tracking software sometimes swaps labels (for example, it confuses a front paw with a hind paw) or jumps a marker onto the wrong body part. These errors produce impossible body shapes and movements. When a frame fails a body check, the **whole frame** is removed, because it is impossible to know which body part was mislabelled.

Jitter spikes are common on the beam, where the paws are partly hidden: a paw marker briefly jumps 1–2 cm off and straight back. A single spike of this kind produces an acceleration above 100 m/s², which no mouse paw reaches.

**How the limits were chosen:** in footprint sessions, which are the most reliably tracked, normal walking never came close to failing these checks. Body length stayed between 80% and 122% of normal, the hind paws were never ahead of the front paws, no paw moved more than 2.5 cm between frames, and no paw showed a jitter spike above 6 mm. The tracking errors, by contrast, produced body lengths as short as 1% of normal, jumps of up to 6.5 cm and spikes of up to 2 cm.

> **Warning in the log: "CHECK THIS VIDEO".** The nose is probably tracked incorrectly throughout the session. This is detected in two ways: more than 20% of the trial fails the body checks, or the nose ends the recording behind the point where it started while the paws move forward. Since the nose also sets the end of the trial (Step 2), that session's trial duration and measurements are not reliable. Re-track the video or exclude the session.

### Step 5: Recalculate all measurements from the cleaned positions

**What happens:** every measurement with a known formula (heights, toe clearance, paw drag, step width and length, protraction/retraction, joint angles, paw speeds and accelerations) is recalculated from the positions cleaned in Steps 3 and 4. Paw speeds and accelerations use the same smoothing as the original calculation scripts (Savitzky-Golay, 5-frame window). The values in the original *Kinematics* sheet are not used for these columns.

**Why:** the program that created the original *Kinematics* sheet applied an automatic "outlier" correction to every measurement. Because a paw spends most of its time resting on the floor, that correction treated every fast paw movement as an error and smoothed it away. As a result, paw speeds in the original sheet are about **10 times too low**, and the highest points of toe clearance and step length are cut off. Recalculating from the positions, which were never affected by that correction, restores the real values.

**Things to know:**

- Nose height and tail tip height are always measured from the left-side camera, so every session measures them the same way (the original files were inconsistent).
- On the beam, nose height and tail tip height keep their sign. A tail hanging below the beam is therefore negative, not positive.
- If a measurement cannot be recalculated (no formula, or its body parts are missing from the positions sheet), it is copied from the original sheet and the log says so ("Kept from Kinematics sheet"). Treat those columns with caution, because they have not been cleaned.

### Step 6: Limit height measurements to the first part of the walkway

**What happens:** if the height cutoff is switched on, all height, toe clearance and paw drag columns are kept only until the **right hind toe** first reaches the cutoff position (X = −0.020 m in camera coordinates, near the middle of the walkway). The same position is used for the old and the new setup. After that moment, these columns are left empty. All other columns are not affected.

**Why:** height measurements are considered reliable only in that part of the walkway.

**Special case:** occasionally, the hind toe reaches the cutoff *before* the starting point comes into view (Step 1). No part of the trial would then be left for height measurements. In that case, heights are measured from the moment the hind paws start moving (5 mm, as in Step 1) until the cutoff. All other measurements and the trial duration still use the normal trial window. The log reports this, and the output file shows exactly which time range the heights came from (see "Height Window" in Step 10).

> **For your methods section:** "When the hind paw reached the height cutoff before the tail tip came into view (n = X sessions), heights were measured from the start of hind paw movement up to the cutoff; all other measurements used the standard trial window." Count X from the log.

### Step 7: Measure heights relative to the floor or the beam

**What happens:** height, toe clearance and paw drag values are converted into distances above the surface the animal walks on.

**Why:** the cameras record positions in their own coordinates, not relative to the floor, and the right-side camera records the image upside down. To express heights as "how high above the surface", the surface level must be known. The script finds the right-camera columns by their values (raw upside-down coordinates sit around 0.5 m), not by column position.

There are three ways the surface level is found:

**a) Auto, groundwalk / gridwalk / swimming (recommended):** the floor level is measured in each session from the **hind toes**. A toe rests on the ground for most of each step, so a low point of its path marks the floor:

- left camera: the 10th percentile of the left hind toe height;
- right camera (upside down): the 90th percentile of the right hind toe height.

Only frames inside the trial window, and before the height cutoff (Step 6), are used. This corrects for small differences in camera position between sessions.

**b) Auto, beam walk:** the floor rule above does not work on the beam, because:

- the beam is slightly tilted in the image: its height changes by 5–10 mm along the walk;
- its level changes between recording days by up to 15 mm, so no fixed value fits;
- the hind toes often slip 10–15 mm below the beam for long stretches, which would pull a low-percentile "floor" down to the slip level.

Instead, the script finds the beam surface from the **front toes while they stand still** (moving less than 0.5 mm per frame) over the whole trial. On every tested session, a standing front toe sits on the beam within 2–3 mm. A straight, tilted line is fitted through these points for each camera, using a fit that ignores outliers. Each height is then measured from the beam directly below that body part, frame by frame. **A paw below the beam therefore gets a negative height**, which is real information on the beam (for example, a slip).

Two checks protect this step:

- **Tilt check:** if the fitted tilt is outside the range seen in 1405 sessions (for example, because the animal barely moved or stood with a front paw lifted), the typical tilt is used and only the beam level is fitted. The log says so ("Beam tilt could not be fitted").
- **Level check:** if the beam level is more than about 3 mm outside the range seen for that setup, the front toes were probably not on the beam (for example, the animal was hanging below it). The log shows **"CHECK THIS VIDEO: beam level outside the range"**, and the heights of that session are not reliable.

At least 30 standing front-toe frames are needed per camera. With fewer, the heights from that camera are left as recorded and the log says "Floor not estimated".

**c) Fixed:** a predefined value for each species, test and setup is used for the right (upside-down) camera; for swimming, an extra offset is also added. Left-camera values are used as recorded. Fixed values do not follow the camera position or the beam tilt of each session. If no value exists for your combination of settings, the heights are left as recorded **without a log message**. Use *auto* unless you need to reproduce older results.

### Step 8: Keep paw speed and acceleration only while the paw is moving

**What happens:** for each paw, its speed and acceleration values (Vx, Vy, Speed, Ax, Ay, |Acc|) are kept only in frames where that paw moves faster than the swing speed threshold. In the other frames (paw on the ground) they are left empty. A threshold of `0` keeps every frame.

**Why:** paw speed and acceleration are meant to describe the step itself. A paw on the ground only shows tiny tracking noise, which would pull the averages down.

| Test | Default threshold | Reason |
|---|---|---|
| Groundwalk and gridwalk | 0.1 m/s | Resting paws (about 0.02 m/s) and moving paws (about 0.5–0.6 m/s) are clearly separated; 0.1 m/s sits between them |
| Beam walk | 0.03 m/s | Paws grip and slide slowly on the beam, with no clear gap between resting and moving, so only tracking noise is removed |
| Swimming | 0.1 m/s | Not measured yet; general default |

These defaults currently apply to both species. The *Acomys* values are provisional: resting *Acomys* paws show more tracking noise (about 0.05 m/s) and their steps are faster (0.5–1.3 m/s), so 0.15–0.2 m/s may suit them better once more *Acomys* sessions have been tested.

If a paw's column contains only zeros in the original data, it carries no information. It is emptied and the log says "no data in…".

> **This is the main reason the speed and acceleration columns contain gaps.** Roughly half of every paw's frames are resting frames, so this is expected.

### Step 9: Add quality-control values

**What happens:** quality-control columns are added to the *Kinematics* sheet. Each has one value per session (the same in every row), so it also appears in merged result files like any other measurement.

| Column | What it shows | Good value |
|---|---|---|
| QC Tracked Frames (%) | Share of the trial in which all four paws have a valid (cleaned) position | Close to 100 |
| QC Hind Ahead of Front (%) | Share of frames in which a hind paw was ahead of the front paw on the same side, before the body checks removed those frames (a sign of label swaps) | Close to 0 |
| QC Step Length SD (Left) / (Right) (m) | Variability of step length. A value near zero suggests the front and hind paw markers were placed on the same paw | Clearly above 0 |

If all four paws are tracked in less than 70% of the trial, the log shows a **"Low tracking"** message. The session is still processed, but its paw-based results rest on fewer frames than usual. This mainly occurs on the beam, where the beam itself hides the paws.

### Step 10: Calculate summary statistics and save the results

**What happens:** the script creates one new file per session, `<session name>_filtered.xlsx`, in the output folder. It contains:

- **Positions (used):** the original tracked positions, unchanged.
- **Kinematics:** the frame-by-frame measurements of the trial window (Steps 1–9), followed by an empty row and then:
  1. **Time Duration:** the length of the trial in seconds, from the start (Step 1) to the end (Step 2). The special height rule (Step 6) does not change it.
  2. **Summary statistics** for each column: Mean, Std, Median, Min, Max, Max_Normalized_Mean (mean after dividing by the maximum) and CV (coefficient of variation: Std / Mean).
  3. **Height Window (start, end s):** the first and last time of the frames used for height measurements.

Empty cells are ignored in the statistics, so each measurement is summarised using only its valid values.

---

## Part 3: Understanding the log file

Each run creates its own log file in the output folder, named after the input folder and the date and time of the run, for example `error_log_Beam_2026-11-25_14-03-12.txt`. No log is ever overwritten, so several batches can share one output folder. The top of each log records the input folder, the output folder and the settings used.

The log lists every session as **SUCCESS**, **WARNING**, **SKIPPED** or **ERROR**. A session marked WARNING has still been processed; the messages below it explain what was removed or changed.

| Message | What it means | What to do |
|---|---|---|
| Nose left the frame or stopped being tracked at… | False tracking after the nose left was removed (Step 2) | No action required. For very large cuts, review the video to confirm |
| Placeholder (frozen) positions removed… | Frozen positions were removed (Step 3) | No action required |
| Implausible positions removed… | Impossible frames, jumps or jitter spikes were removed (Step 4) | No action required, unless a large part of the trial is affected |
| **CHECK THIS VIDEO:** …failed the body checks / …nose ends behind where it started | The nose tracking is unreliable in this session (Step 4) | Re-track the video or exclude the session |
| Kept from Kinematics sheet… | Some measurements were copied without cleaning (Step 5) | Use those measurements with caution |
| Start marker appeared … after the height cutoff | Heights were measured with the special rule (Step 6) | Count these sessions for your methods section |
| Beam tilt could not be fitted… | The typical beam tilt was used; only the beam level was fitted (Step 7b) | No action required |
| **CHECK THIS VIDEO:** beam level outside the range… | The front toes were probably not on the beam (Step 7b) | Check the video; exclude the heights of this session if confirmed |
| Floor not estimated (reason); heights left as is | Heights could not be converted to height above the floor or beam (Step 7) | Read the reason given and check the toe tracking or the start marker |
| …no data in… | A paw's speed or acceleration column was empty in the original file (Step 8) | No action required |
| Low tracking… | All four paws were tracked in less than 70% of the trial (Step 9) | Interpret paw-based results with care; consider reviewing the video |
| Mean of empty slice (and similar RuntimeWarnings) | A measurement had no valid values in this trial | Usually explained by one of the messages above |

---

## Part 4: Testing and validation

The filtering algorithm was tested on 805 sessions: 114 footprint, 349 gridwalk and 342 beam walk. All sessions were processed with the tail tip as starting point, new settings, height cutoff on, automatic floor reference and the default swing speed threshold.

| | Footprint | Gridwalk | Beam walk |
|---|---|---|---|
| Sessions processed | 114 | 349 | 342 |
| Sessions that failed to process | 0 | 0 | 0 |
| Sessions where false tracking was removed at the end | 21 | 90 | 264 |
| Sessions with frames removed by the body checks | 0 | 14 | 290 (median 1.4% of the trial) |
| Sessions with jitter spikes removed | 25 | 84 | 320 |
| Highest paw acceleration (m/s²) | 84 | 163 | 175 |
| Sessions flagged "CHECK THIS VIDEO" | 0 | 2 | 1 |
| Sessions with "Low tracking" | 0 | 0 | 21 |
| Typical trial duration (s) | 1.5 | 1.8 | 4.1 |

Without the filtering, paw accelerations of up to 300 m/s² appeared in the results, far beyond what a mouse can achieve.

> These results were obtained before the beam-surface reference (Step 7b) was introduced. That change affects only beam height values and adds the beam level check, so the beam "CHECK THIS VIDEO" count may now be higher. The beam line limits themselves were set from 1405 beam sessions (old and new setup).

---

## Part 5: Limitations

- **The limits were set using this dataset.** They assume the same recording setup (100 frames per second, the same camera position, and animals walking in the same direction). If the setup changes, the limits must be checked again. *Acomys* settings are based on only 9 groundwalk sessions so far and will be reviewed as more data becomes available.
- **The height cutoff position is fixed** (X = −0.020 m) for both setups. If the camera is moved, check that this position is still near the middle of the walkway.
- **Beam and gridwalk tracking is less steady.** Even after jitter spikes are removed, a small number of unrealistically high acceleration values (100–175 m/s²) remain: about 220 frames across 105 of the 342 beam sessions, and about 20 frames across 14 gridwalk sessions. Averages and medians are hardly affected, but the **Max** values are. For these tests, report the mean or median acceleration rather than the maximum.
- **Removing a whole frame is conservative by design.** When a frame fails a body check, correctly tracked body parts in that frame are removed too.
- **The nose determines the end of the trial.** If the nose is poorly tracked, the end may be wrong. The "CHECK THIS VIDEO" warning exists for this, but only the video can confirm it.
- **Beam heights depend on the front toes standing on the beam.** If the animal hangs from or turns on the beam, the beam line can be wrong. The beam level check catches large errors, not small ones.

---

## Part 6: Checklist for each processing run

1. Decide on the settings and use **the same settings for every file** you will compare.
2. Delete any existing `*_filtered.xlsx` files in the output folder for sessions you want processed again. The script skips any session that already has a filtered file.
3. Run the script and answer the questions (Part 1).
4. Open the log file of the run (`error_log_<input folder>_<date and time>.txt`) and:
   - re-track or exclude any session flagged **CHECK THIS VIDEO**;
   - count the sessions that used the special height rule (Step 6) for your methods section;
   - look at any session with **Low tracking** or a low **QC Tracked Frames (%)**;
   - check any session listed under **ERROR**.
5. Review a sample of flagged videos to confirm that the removed data matches what is visible in the recording.

---

## Appendix: adjustable limits (for the person maintaining the script)

These values are set at the top of `optimized_excel_filtering_v2.py`, except the height cutoff position, which is set inside `filter_excel_by_column`. Change them only if the recording setup changes or a check proves too strict or too lenient.

| Setting name | Default | Used in |
|---|---|---|
| `START_MOVE_TOL` | 0.005 m | Steps 1 and 6 (how far a body part must move to count as appearing) |
| `NOSE_EXIT_TOL` | 0.001 m | Step 2 (how close to the exit counts as "reached") |
| `NOSE_HOLD_FRAMES` | 5 frames | Step 2 (how long the nose must be lost) |
| `NOSE_EXIT_ZONE` | 0.02 m | Step 2 (how close to the exit a loss must be) |
| `FROZEN_MIN_REPEATS` | 1 | Step 3 |
| `MAX_JUMP_BY_SPECIES` | 0.03 m per frame (*Mus*); 0.04 m per frame (*Acomys*) | Step 4 (assumes 100 frames per second) |
| `HIND_AHEAD_TOL` | 0.01 m | Step 4 |
| `BODY_LENGTH_RANGE` | 70–130% | Step 4 |
| `SPIKE_MAX_M` | 0.008 m | Step 4 (jitter spikes) |
| `MAX_BAD_FRACTION` | 20% | Step 4 ("CHECK THIS VIDEO" warning) |
| `threshold_val` (height cutoff) | −0.020 m (right hind toe X) | Step 6 |
| `FLOOR_PCT` | 10 | Step 7a (which percentile of the hind toe height is the floor) |
| `BEAM_STILL_M` | 0.0005 m per frame | Step 7b (how still a front toe must be to count as standing) |
| `BEAM_MIN_FRAMES` | 30 frames | Step 7b (minimum standing frames to fit the beam line) |
| `BEAM_SLOPE_RANGE` / `BEAM_SLOPE_DEFAULT` | Right −0.025 to 0.0 (default −0.010); Left −0.020 to 0.002 (default −0.007) | Step 7b (tilt check) |
| `BEAM_LEVEL_RANGE` | Per setup and camera, in metres | Step 7b (level check) |
| `SUBTRACTION_MAP` / `OFFSET_MAP` | Per species, test and setup | Step 7c (fixed floor values) |
| `SWING_SPEED_BY_SPECIES` | 0.1 m/s (groundwalk, gridwalk); 0.03 m/s (beam), for both species (*Acomys* provisional) | Step 8 |
| `SWING_SPEED_DEFAULT` | 0.1 m/s | Step 8 (tests without their own value, e.g. swimming) |
| `MIN_TRACKED_PCT` | 70% | Step 9 ("Low tracking" message) |
