# AGENTS.md

Guide for AI agents and contributors working on this repository. Read this
before changing code. User-facing docs are in [README.md](README.md).

## What this is

**Head Tracker**: head tracking with cheap cameras (PS3 Eye or any webcam) for a **Unity** application. The app
is called Head Tracker everywhere the user sees it; the Python package keeps its internal name `ps3eye`. The head
position is sent via UDP to Unity (the only intended receiver). Two variants:

| Variant | Hardware | Principle |
| --- | --- | --- |
| `dual` | 2 cameras, 1-2 coloured markers on the head | Stereo triangulation (HSV marker detection), eye position from head-local offsets |
| `single` | 1 IR camera, rig with exactly 3 IR LEDs (freely placed) | P3P/solvePnP pose of the rig, tracked point (e.g. between the eyes) |

Everything runs in a desktop app (Electron + React) that starts a Python
backend (FastAPI). There are no OpenCV windows; images reach the UI as MJPEG.

## Repository layout

```
backend/                 Python package "ps3eye" (FastAPI backend, tracking, calibration, CLI, Unity export)
  ps3eye/
    __main__.py          CLI: cameras | camera-check | serve | openapi | setups | track
    paths.py             data locations (PS3EYE_DATA_DIR, active setup, fake data dir)
    setups.py            named setups per variant (file level), section import
    setup_status.py      setup checklist / next step / tracking blockers
    demo.py              animated help demos (fake scenes + hints)
    hardware.py          settings -> camera specs, real vs. fake camera manager
    common/              cameras (backends, manager, fake scenes), settings base/store,
                         camera library (intrinsics across setups), PS3 Eye USB ports,
                         One-Euro filter, log analysis, UDP monitor
    dual/                settings, detection, triangulation, tracker, calibration maths,
                         calibration store, eye position, head geometry, swap, dataset
    single/              settings (RigGeometry), LED detection, rig pose (P3P), tracker,
                         calibration store
    unity/               linked Unity project (checks, editor lookup, open/closed), export, batch build;
                         template/ = the C# files copied into the project
    sessions/            everything that owns the cameras: preview, track, calibrate,
                         head_geometry, benchmark, collect_dataset, single_calib (+ registry)
    api/                 FastAPI app, state, events (WebSocket), routers, setup service
  packaging/             PyInstaller entry + spec of the bundled backend (Windows installer)
  tests/                 pytest, no hardware needed (fake cameras)
desktop/                 Electron + electron-vite + React + TypeScript + Tailwind + shadcn/ui
  src/main/              Electron main: starts/monitors the Python backend (backend.ts)
  src/preload/           typed IPC bridge
  src/renderer/src/
    features/            pages (overview, cameras, dual/*, single/*, screens, tools, settings, setups)
    components/          camera views/overlays, 3D scene, settings form, setups dialogs, layout
    lib/                 API client (openapi-fetch), TanStack Query hooks, events, helpers
    i18n/locales/en.json all UI texts
data/                    runtime user data - gitignored, never in the repo or a build
data-fake/               copy of data/ used with --fake - gitignored
```

## Environment and commands (Windows)

- Python: **only** the project venv `.venv` (Python 3.12). Never conda.
- Setup: `py -3.12 -m venv .venv` then `.venv\Scripts\pip install -e "backend[dev,ps3eye]"`
  (`ps3eye` extra builds pseyepy from source, needs MSVC Build Tools; PS3 Eyes need the WinUSB driver, e.g. via Zadig).
- pseyepy is pinned to the fork `DasBauert/pseyepy` (upstream crashes on camera reopen, see upstream PR #36; branch `fix/release-gil-in-read` adds that `read()` releases the GIL while waiting, otherwise a running PS3 Eye slows the whole backend). pip does not
  replace an installed pseyepy when only the pin changes: run `pip install --force-reinstall --no-deps "pseyepy @ git+<url>@<commit>"`
  and check with `pip freeze`.
- OpenCV: `opencv-python-headless` only - never install a second OpenCV variant next to it.
- Frontend: `cd desktop && npm install`.

| Task | Command |
| --- | --- |
| Run app (real cameras) | `cd desktop && npm run dev` |
| Run app (simulated cameras) | `cd desktop && npm run dev:fake` |
| Backend tests | `cd backend && ..\.venv\Scripts\python -m pytest -q` |
| Typecheck / lint / build | `cd desktop && npm run typecheck && npm run lint && npm run build` |
| Format frontend | `cd desktop && npx prettier --write src` |
| Regenerate TS API types | `cd desktop && npm run gen:api` (after any backend route/model change) |
| Windows installer | `cd desktop && npm run dist` (needs the `build` extra: PyInstaller; `dist:dir` = unpacked only) |
| Headless tracking | `.venv\Scripts\python -m ps3eye track [single\|dual] [--setup NAME] [--fake]` (asks without `--setup`; does not change the active setup) |

When running Electron from a VS Code terminal, unset `ELECTRON_RUN_AS_NODE`
(`env -u ELECTRON_RUN_AS_NODE npx electron .`). For automated UI checks, build
and start with `--fake --remote-debugging-port=9333` and point
`PS3EYE_DATA_DIR` at a scratch copy of the data - never at the user's `data/`. Also check UI
changes with `npx electron-vite dev -- --fake --remote-debugging-port=9333`: only dev runs React's StrictMode,
which runs effect cleanups once right after mounting - a production build alone hides such bugs.

## Conventions

- **Language:** all code, comments, docstrings, identifiers, log/error messages and UI
  texts are **English**. UI strings live in `en.json` (i18next), never hard-coded.
- Python: type hints, small pure functions for maths (testable), dataclasses/pydantic
  models; settings models are frozen and strict (`extra="forbid"`).
- Frontend: pages call only the hooks in `lib/queries.ts` (no raw fetch); prettier
  formatting; components in `components/ui/` are shadcn-generated (do not edit/lint).
- Keep line endings LF in sources (Python writes use `newline="\n"`).
- Every backend change gets tests; run pytest, typecheck, lint and build before committing.
- Commit after every change, to branch `desktop-app` (not `main`), with the trailer
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Push only when asked.

## Architecture essentials

- **One process owns the cameras.** `CameraManager` hands them to exactly one
  **session** at a time (`POST /api/session {variant, kind, params}`); a new session
  replaces the old one only with `replace=true` (otherwise 409 and the UI asks).
- Sessions run in their own thread; hooks `on_open/on_frames/on_settings/on_close/
  telemetry/action/display_frames`. Frames go to a `FrameHub`; MJPEG streams at
  `/api/stream/{role}?view=raw|mask...`; telemetry/session/settings/setup events via
  WebSocket `/ws/events` (~30 Hz).
- **Settings** are pydantic models with UI metadata (`group`, `apply` live/restart/mixed,
  `widget` camera/zones/rig, `labels`); the settings page is generated from the schema.
  Changes apply live; device/mode changes reopen the cameras.
- **Cameras:** backends `pseyepy` (PS3 Eye, identified by USB port via libusb, stored in
  `CameraRef.path`) and `opencv` (DirectShow, device path). Resolution/FPS `null` = Auto.
  Exposure/gain are in the chosen camera's own units (`null` = its default). Each backend reports its
  controls (range, step, default, auto/manual) and the UI builds its sliders from them; on Windows
  `common/dshow_controls.py` reads and sets them via DirectShow. Windows virtual cameras mirroring a PS3 Eye are hidden.
- **Frame pairs:** the cameras run unsynchronised. With several cameras `CameraLease.read_all` runs one reader thread
  per camera and pairs the frames closest in time (at most half a frame apart; one plain read per camera would lock
  the pairs up to a whole frame apart). `DualTracker.process(..., times)` then interpolates the newer camera's blob
  to the older frame's capture time. This needs the pseyepy fork (its `read()` releases the GIL) - with upstream
  pseyepy the reader threads block each other.
- **Fake mode** (`--fake`): synthetic scenes (`FakeDualScene`, `FakeSingleScene`) render
  markers/LEDs/checkerboards so every page works without hardware; uses `data-fake/`.
- **UDP packet to Unity:** 48 bytes, little endian, 6 doubles: x, y, z (cm), capture epoch (s), 0, 0.
- **Process lifecycle:** the Electron main process allows one app instance and starts the backend with
  `--watch-stdin`: closing the app ends stdin, the backend stops its session and exits (also when the app dies);
  a kill only follows after 6 s.
- **Installed app:** electron-builder packs the PyInstaller one-folder backend as `resources/backend/`; `backend.ts`
  starts `headtracker-backend.exe` when `app.isPackaged`. The bundle (`sys.frozen`) keeps its data in
  `%APPDATA%\Head Tracker\` (`paths.home_dir`; `PS3EYE_HOME` overrides). The installer is not code-signed.
- **Position logs:** with `log_positions` every tracking run writes `data/<variant>/logs/positions_<time>.csv`
  (last 30 kept); the log analysis picks the newest or a chosen one.

## Setups (data model)

- A **setup** is a named, complete configuration per variant:
  `data/<variant>/setups/<id>/{setup.json, settings.json, calibration.json, progress.json}`;
  `data/<variant>/active_setup.json` points to the active one. All changes go to the
  active setup. Without an active setup nothing can be saved (`NoActiveSetup` -> 409) and
  the UI shows "Create your first setup".
- "Load from another setup" copies **sections** (`setups.SECTIONS`, e.g. `intrinsics_a`,
  `stereo`, `world`, `marker-colors`, `rig`) into the active setup.
- **Intrinsics belong to the physical camera:** `common/camera_library.py` searches all
  setups (both variants). If the selected camera is uniquely identifiable (has a stable
  path) and the active setup has no intrinsics for it, they are copied automatically
  (`from_setup` is recorded and shown); index-only cameras are only offered.
- Old flat data (`data/<variant>/settings.json` etc.) is migrated once into a setup "Default".
- Logs, dataset and head model stay in `data/<variant>/`.

## Dual variant

- Setup order: Cameras -> Calibration -> Marker colours -> Exclusion zones -> Head & Markers; then Tracking.
- Calibration wizard: intrinsics A, intrinsics B (small checkerboard), camera pair /
  stereo (large board), world origin, review. World origin: four choices - Camera A (default) or Camera B
  (position and axes of that camera), Click point or Enter (axes from edge clicks or the camera axis, origin clicked
  or typed); Apply is at the bottom. Other methods were rejected by the user. Edges lying in a plane through both cameras (parallel to A-B or at camera height)
  are degenerate; vertical edges are safe.
- Capture steps: auto-capture only takes a board held still (`STILL_PX`/`STILL_S`) in a pose not captured yet
  (`NEW_POSE_PX` from every capture; setting `calib_require_new_pose` switches that part off), at most once per second; "Capture" bypasses that. The fake board moves like a
  hand (move, hold). After computing, each capture has its reprojection error (`per_view`, by capture id); `remove`
  drops captures and computes again.
- Corners: the `cornerSubPix` window shrinks with the corner spacing (`subpix_half_window`; a fixed 11 px window was
  off by pixels on distant or oblique boards). A board with inner corner counts both odd or both even looks the same
  turned by 180 degrees, so the cameras may number it from opposite ends: `align_corner_order` reverses camera B's
  corners where that fits the relative pose most captures agree on (stereo only).
- The board (inner corners, square size) is set per capture step on the page and locked from the first capture on
  (Reset/Clear all unlocks); if it changes anyway, the session discards its captures - one calibration, one board.
- HSV thresholds: the hue is a circle, `hsv_lower[0] > hsv_upper[0]` runs across 0 (`color_detect.hsv_in_range`; always use it, not `cv2.inRange`). Stored as OpenCV hue 0-179, the UI's colour wheel shows degrees (value x 2).
- Both markers are filtered with identical One-Euro filters; filters reset after gaps.
- Marker search: first near the marker's last position, then the whole image if it is not found there, it touches the edge
  of the search square or its distance is unknown. Square size (`search_half_px`): focal length x (`max_jump_cm_per_s` x frame
  time) / distance to that camera, plus marker radius and a buffer. After a rejected outlier the next frame searches everything.
- Plausibility checks (`dual/tracker.py`): every blob pair must show one point (`Triangulator.triangulate_checked`:
  reprojection error <= `max_pair_error_px` x width/640, in front of both cameras, finite); otherwise the 3 largest blobs
  per camera are paired and the best fitting pair is used, else the frame is a `mismatch` (= not detected). Marker B is
  ignored when its distance to A misses |`marker_b_local_offset_cm`| by more than `marker_b_distance_tolerance_cm`; while B
  is lost the last two-marker rotation is held for 0.5 s (`eye_method "held"`). The outlier limit grows with the time
  since the last accepted pose. A distractor on the epipolar line of the marker can still win: exclusion zones remain the cure.
- EXPERIMENTAL test mode (setting `adaptive_hsv_test`, switch on the tracking page, off by default): `dual/adaptive_hsv.py` lets
  the colour range follow the marker in that near search. Removal steps are at the top of that file.
- Head & Markers page (id `head-geometry`): first row cameras + automatic measurement, below it the same editor layout as the Single rig (axis views, positions, presets, 3D view) with marker A fixed at the origin. Marker B and the tracked point can be dragged or typed; during a measurement the editor is read-only and shows the measured values, Apply saves them and returns to the preview. Every capture has a unique `id` in the still image URL (otherwise "measure again" showed cached old images).
- Eye position: two-marker head rotation (no-roll assumption) or "looks at target" fallback. One marker (chosen on the marker colours page) always uses the target point; `target_point_cm` is `null` until set and then blocks tracking (`needs_target_point`). The head measurement then needs and shows only marker A.
- Head coordinates are left-handed: X = the person's right = left in the image of camera A. Head views and the 3D preview mirror X accordingly.
- `CameraView.onImagePick`: hold to zoom in around the pointer, release to pick (head eye clicks, measure point).
- Review shows camera B seen from A per coordinate and angle (yaw, pitch, roll); the same per camera to the origin if the origin is not a camera.
- 3D view: 10 m frusta, lightly tinted shared field of view, head model with orientation. Camera images do not show the coordinate system.
  Tracking coordinates are left-handed, three.js is right-handed: `Scene3D` negates Z (`toScene`/`toDir`), else the room
  is shown mirrored.

## Single variant

- Setup order: Camera -> Rig -> Calibration; then Tracking.
- Rig: exactly 3 LEDs, free geometry in rig coordinates as the camera sees it frontally
  (X right in the image, Y up, Z towards the camera), plus a tracked point. LEDs must
  not be collinear; a flat rig facing the camera is ambiguous (editor warns).
- Pose: all LED assignments x P3P solutions, choose the one facing the camera (the user
  roughly looks at the origin) with least roll / closest to the last pose, then LM tracking.
- Calibration: two stations at known distances -> focal length. X = 0 / Y = 0 of the output is the rig's tracked point on the camera axis.

## Screens & Unity (both variants)

- Page `screens` (Live section): measure points (tracker averaged over 1.5 s, measure tool or typed), screens with
  diagonal + aspect, the points assigned to their corners **as the viewer sees them** (tl/tr/bl/br), any number and
  arrangement. Stored in the setup's `calibration.json` under `"screens"` (setup section `screens`); maths in
  `common/screens.py` (pure, tested), routes in `api/routers/screens.py`.
- Placing a screen: 3-4 corners -> rigid fit of the known rectangle (Kabsch); 2 opposite corners or the top/bottom
  edge -> **upright** (no roll, no tilt; up = mean up of the screens fitted from 3+ corners, else tracking Y, so a tilted
  origin camera does not tilt it; a tilt from the corners' heights was rejected: 1 cm noise ~ 15 deg); a side edge alone
  is an error (door); or **attached**: one of its edges (left/right/top/bottom as the viewer sees it) on an edge
  of another screen, edge middles on each other, angle on the viewer side (180 flat, <180 towards the viewer, >180
  box); no corners then, cycles are an error. Fine adjustment (offset right/up/towards the viewer, yaw/pitch/roll about
  up/right/into) is in the screen's own frame; screens attached to it follow.
- Tracking coordinates = Unity axes (cm / 100 = m). Screen frame: right, up, into = right x up (away from the viewer).
- Unity link: project folder + one of its existing scenes (`scene_path`, listed in the status); the rig is set up in
  it. Export writes to `Assets/HeadTracking/` (all classes in namespace `HeadTracking`):
  `HeadTrackingLayout.json`; `Runtime/Tracking/` `HeadTrackingReceiver` (UDP) + `OneEuroFilter`;
  `Runtime/Projection/HeadTrackingProjection` (off-axis projection, near plane on the monitor); `Runtime/Layout/`
  `HeadTrackingLayout` (JSON) + `HeadTrackingScreens` (places monitors/cameras for the projection, signs 1, monitor i
  -> display i); `Editor/HeadTrackingSceneBuilder`. Receiver and projection are the user's own
  Unity scripts (FaceToCamera_Opentrack, OpentrackUdpRunner), only renamed - keep their logic. No compatibility
  code for old exports or old script names: old files are simply deleted.
- Page layout: row 1 cameras + capture panel | points (scroll in their card, as high as the cameras); row 2 fits
  the window: 3D view (shrinks) + Unity project | screens (scroll), so changes can be checked in 3D at once.
  There is no viewer/head position setting: new screen cameras start at the tracking origin, existing ones keep
  their place (the projection moves them with the head).
- Points are output coordinates. New extrinsics, a new/removed world origin and a camera swap convert them so they
  keep their place relative to camera A (`calibration_store.converted_screens` via raw camera-A coordinates); screens
  follow (corners, attachments, fine adjustment in their own frame). New intrinsics or a single calibration keep them.
  The user wants the layout kept, never deleted.
- Unity rig coordinates: the main screen (lowest display) is at the rig's origin with its axes (right/up/into =
  X/Y/Z); `HeadTrackingLayout.json` holds everything relative to it plus `origin` (the tracking origin's place in the
  rig), which `HeadTrackingScreens` gives the "Tracking Origin" transform - the projection maps the head through it.
- "Set up scene" (the only Unity action; it also writes the files): closed project -> Unity batch mode (`unity/build.py`, success = log line "[HeadTracking] Scene
  saved"); open project -> `.build-request` file, the editor's watcher builds when it gets the focus. The
  builder adds only the rig ("Head Tracking Rig": tracking origin, screens, cameras) to the chosen scene; what is
  shown is the user's own content, independent of monitors and cameras - rebuilding only updates the rig.

## Help, overview, tools

- Every page has an (i) help dialog: steps from `en.json` (`help.<variant>-<page>`) plus an
  animated demo streamed from `/api/demo/<variant>-<page>` where available. Calibration has this per wizard step
  (`<variant>-calibration-<step>`): the i button and "Show me how" next to the stepper open the current step's help.
- Overview page per variant: setup checklist, next step, tracking blockers; the sidebar
  shows checks; tracking start is disabled until cameras + calibration are done.
- Tools: measure point, benchmark, dataset (dual), log analysis, UDP monitor.

## Status and next steps

- All planned phases are implemented and committed on `desktop-app`.
- Verified with two real PS3 Eyes (pseyepy fork): USB-port enumeration, reopening (benchmark stages),
  640x480 @ 75 fps on both at once, frame pairing (see "Frame pairs").
- Not yet verified with real hardware: OpenCV control probing on real webcams, full calibration/tracking
  runs with markers and boards (the test cameras only saw darkness). The user tests with PS3 Eyes.
- Version 0.1.0 (beta, Windows only). Windows installer (electron-builder + PyInstaller) and MIT licence are in place; the public repository starts
  with a fresh history (old data and legacy scripts are not in it).
