# Head Tracker

Budget Head tracking with cheap cameras for **Unity**. Head Tracker follows your head with one or two
cameras (PS3 Eye or any webcam) and sends its position to Unity in real time. Unity can then
render the scene from your eye position, so your monitors act like windows into a 3D world.

Most of the Code is written by Claude and was never reviewed by a real human!

> **Beta (0.1):** everything works, but I only tested it with my setup. Windows only.

https://github.com/user-attachments/assets/13ab3a59-73ad-414b-b3e9-dbf547abee7e

## Installation

### Download (Windows)

1. Download `HeadTracker-<version>-setup.exe` from the [Releases](../../releases) page and run it.
   The installer is not signed, so Windows SmartScreen warns on the first start
   ("More info" -> "Run anyway").
2. **PS3 Eye only:** install the WinUSB driver once with [Zadig](https://zadig.akeo.ie/):
   *Options -> List All Devices*, pick the PS3 Eye (usually listed as `USB Camera-B4.09.24.1`),
   choose **WinUSB** and click *Replace Driver*. Repeat this for every PS3 Eye. Normal webcams
   need no driver.
3. Start **Head Tracker**. Your settings and calibrations are stored in `%APPDATA%\Head Tracker\data`.

### From source

You need Windows, [Git](https://git-scm.com/), [Python 3.12](https://www.python.org/),
[Node.js 20+](https://nodejs.org/) and, for the PS3 Eye driver, the
[MSVC Build Tools](https://visualstudio.microsoft.com/visual-cpp-build-tools/).

```powershell
git clone https://github.com/DasBauert/Head-Tracker.git
cd Head-Tracker
py -3.12 -m venv .venv
.venv\Scripts\pip install -e "backend[ps3eye]"   # without [ps3eye]: webcams only
cd desktop
npm install
npm run dev        # start the app
npm run dev:fake   # or try everything with simulated cameras, no hardware needed
```

`npm run dist` builds the Windows installer (see [desktop/README.md](desktop/README.md)).

## How it works

There are two variants; pick the one that fits your hardware:

| Variant | Hardware | Principle |
| --- | --- | --- |
| **Dual camera** | 2 cameras, 1-2 coloured markers on the head | Both cameras find the marker by its colour; with the two views the app triangulates its 3D position. A second marker gives the head rotation, so the position can be moved from the marker to your eyes. |
| **Single IR** | 1 camera with an IR filter, a small rig with 3 IR LEDs | The camera sees the three LEDs; from their arrangement the app computes the rig's position and rotation, and from that the point between your eyes. |

## What you need

- **Markers** At least one marker with a color that doesnt match most of the backgrounds colors. Second marker for the head rotation (optional). I used 2 Ping-Pong balls on a rod, put a 5-Milimeter LED inside them and strapped it to my head. As the LEDs emit light, it is easier to track.
- **Cameras** For the dual cam setup, you need two Cameras. I use the PS3Eye, but that you can connect should work. Keep in mind higher resolution will end up in more delay, but more exact tracking.
- **Calibration Checkerboard** A Checkerboard to calibrate the cameras. I recommend at least A3 Format.

## App

The desktop app (Electron + React) guides you through the setup and starts a Python backend
(FastAPI, OpenCV) that owns the cameras and does the tracking. Every frame, the head position
is sent as a small UDP packet to Unity or whatever application you make listen on the UDP port.

## Features

- **Guided setup** with a checklist per variant: cameras, calibration, marker colours, exclusion
  zones, head and marker geometry. Every page has a help dialog with an animated demo.
- **Camera control:** live images, resolution, frame rate, exposure, gain and white balance per
  camera; two PS3 Eyes at 640x480 and 75 fps at once.
- **Calibration wizard:** lens calibration per camera and stereo calibration with a
  checkerboard (automatic capture), world origin at a camera or anywhere in the room.
- **Robust tracking:** search near the last position, plausibility checks for marker pairs,
  outlier rejection, One-Euro smoothing, time alignment of the unsynchronised cameras.
- **Screens & Unity:** measure your monitors with the tracker, arrange any number of screens
  in 3D and set up a Unity scene for them with one click.
- **Setups:** save complete configurations (e.g. per room) and switch between them;
  lens calibrations follow the physical camera.
- **Tools:** 3D view, point measurement, benchmark, position logs with analysis, UDP monitor.
- **Simulated cameras** (`--fake`) to try every page without hardware.
- **Automatic Labeling** Capture images with the markers removed, to train a model for markerless running.

## Unity interface

**UDP packet:** 48 bytes, little endian, six doubles:

| Bytes | Value |
| --- | --- |
| 0-23 | `x, y, z` - head position in cm (X right, Y up, Z forward; Unity axes, so divide by 100 for metres) |
| 24-31 | capture time of the camera frame (Unix epoch, seconds) |
| 32-47 | `0, 0` (reserved) |

The default target is `127.0.0.1:4242` (changeable in the settings).

**Scene setup:** on the *Screens & Unity* page, link your Unity project and pick one of its scenes.
*Set up scene* copies the scripts to `Assets/HeadTracking/` and adds a `Head Tracking Rig` to the
scene: a UDP receiver, one camera per screen with an off-axis projection (the image follows your
eye position) and the screen layout you measured, so everything is set up pretty fast and easy. Your own scene content stays untouched;
setting it up again only updates the rig.

You can also use just the receiver (`HeadTrackingReceiver.cs`) or read the packet with your own
code - any language that can receive UDP works.

## Command line

The backend can run without the app, e.g. to track headless on a second PC:

```powershell
python -m ps3eye cameras                  # list all cameras
python -m ps3eye camera-check dual        # open the cameras of a variant and measure the frame rate
python -m ps3eye setups                   # list the setups of both variants
python -m ps3eye track                    # track and send UDP; asks for the setup, Ctrl+C stops
python -m ps3eye track dual --setup Lab   # with a fixed setup (the app's active setup stays as it is)
python -m ps3eye track --fake --seconds 10
python -m ps3eye serve --port 8765        # backend only, API docs at http://127.0.0.1:8765/docs
```

Run these with the project venv (`.venv\Scripts\python`). In the installed app the same commands
work with `resources\backend\headtracker-backend.exe` in the install folder (by default
`%LOCALAPPDATA%\Programs\Head Tracker`) instead of `python -m ps3eye`.

## Project status

Head Tracker is a hobby project. It is provided as is, without any promise of updates,
support or bug fixes. Issues and pull requests are welcome, but may not get an answer.

## License

[MIT](LICENSE). The PS3 Eye driver [pseyepy](https://github.com/bensondaled/pseyepy) is
Apache 2.0 (used as the fork [DasBauert/pseyepy](https://github.com/DasBauert/pseyepy)).
