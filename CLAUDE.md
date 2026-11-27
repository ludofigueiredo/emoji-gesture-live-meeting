# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

Windows-only tool (README and code comments are in French). It reads a webcam, detects up to two hands with MediaPipe, draws an overlay (3D model, image or emoji) onto the frame on specific gestures, and sends the result to a virtual camera (OBS Virtual Camera driver via `pyvirtualcam`) so Meet/Zoom/Teams show it as part of the video. Code is in `main.py` (capture, gestures, overlay, loop) and `render3d.py` (3D rendering). There are no tests and no linter configured.

## Commands

The Makefile runs recipes through PowerShell (`SHELL := powershell.exe`), so it works from cmd, PowerShell or Git Bash. Pass script options with `ARGS`.

- `make setup`: create `.venv`, install `requirements.txt`, download `models/hand_landmarker.task`
- `make run ARGS="--camera 2 --stats"`: send to the virtual camera
- `make preview`: virtual camera plus a local preview window (`q` quits)
- `make test-local`: preview only, `--no-vcam`, no OBS needed (fastest way to iterate on detection)
- `make test-cam`: launch OBS (if not running), then run to the virtual camera
- `make clean`: delete `.venv`

Direct run: `.venv/Scripts/python.exe main.py [options]`. Default `--camera` is 1, not 0 (index 0 is a Poly camera that returns a grey placeholder).

## Architecture

- **Capture**: `LatestFrame` reads the webcam in a thread and keeps only the newest frame (no queue, no accumulated lag). The loop is paced by new frames, not by a sleep. Detection runs on a frame downscaled to `--detect-width`.
- **Detection**: MediaPipe `HandLandmarker` (Tasks API, `VIDEO` mode, monotonic ms timestamps, `num_hands=2`). `mp.solutions` no longer exists in the installed MediaPipe.
- **Gestures** (`classify`, `metrics`, `heart_metrics`, `two_v_w`): a finger is extended when its tip is more than 1.1x farther from the wrist than its PIP joint. Thumb thresholds are normalised by wrist→middle-finger-base distance and tunable with `--thumb-ext` (`CFG`). Two-hand gestures: `heart` (thumb tips touch, index tips touch, the two points are apart; `--heart-tol`) takes priority over `w` (two V side by side). `Debouncer` needs `--stable` consecutive frames, then holds `--hold` seconds.
- **Modes** (`--mode`): `thumb` (default) shows the 3D dino on thumbs-up (roll-only rotation, always facing the camera), the Wesype logo (`assets/wesype_logo.jpg`) on the two-hand W, the Fluent heart on the two-hand heart; `--triggers` selects the gestures. `follow` shows the model on the hand permanently with full 3D rotation. `gesture` draws a fixed 2D emoji at top-left.
- **3D** (`render3d.py`): `moderngl` headless OpenGL context, 4x MSAA, `trimesh` loads `.glb/.gltf/.obj` (or a built-in procedural thumbs-up). Hand orientation comes from `hand_world_landmarks` (`hand_rotation`; `roll_only` keeps just the in-plane roll). `dino.glb` lies flat, hence the default `--model-rot 90,0,0`.
- **Preview**: `draw_debug` draws the skeleton and measured values on a copy of the frame; it never reaches the virtual camera.
- Frames are sent to the vcam in BGR; the RGB conversion is only for MediaPipe. A 90-frame all-black run prints a warning about the wrong or busy camera.

## Gotchas

- OBS must be installed only for its driver. Do not start OBS's own virtual camera while the script runs, or `pyvirtualcam.Camera` fails ("Caméra virtuelle indisponible").
- Only one process can hold the webcam. A forgotten `make` in another terminal gives a black image.
- MediaPipe handedness labels assume a mirrored image, so they are inverted on this non-mirrored stream (`--flip-hand` flips the model face).
- `assets/emojis/*.png` are Microsoft Fluent Emoji (MIT, license text next to them). Adding a 2D emoji gesture needs `EMOJIS`, `classify` and the PNG in `assets/emojis/`.
