"""Command line: python -m ps3eye <command>

  cameras [--fake]                          list the cameras of all backends
  camera-check [single|dual] [--fake]       open the cameras of a variant and measure the FPS
  serve [--fake] [--port N] [--watch-stdin] start the backend for the desktop app
  openapi --out FILE                        write the OpenAPI schema (source of the UI's TS types)
  setups [--fake]                           list the setups of both variants
  track [single|dual] [--setup NAME] [--fake] [--seconds N]
                                            tracking without UI, Ctrl+C stops; without --setup it asks
"""

import argparse
import sys

from . import paths


def _cameras(args) -> int:
    from .common.camera_backends import BACKENDS
    from .hardware import make_camera_manager

    if not args.fake:
        for backend in BACKENDS.values():
            ok, reason = backend.available()
            print(f"backend {backend.name} ({backend.label}): {'available' if ok else 'unavailable - ' + reason}")
    cameras = make_camera_manager(fake=args.fake).list_cameras()
    print(f"{len(cameras)} camera(s) found")
    for cam in cameras:
        print(f"  [{cam.backend}] id={cam.id}  {cam.name}" + (f"  ({cam.path})" if cam.path else ""))
    return 0


def _camera_check(args) -> int:
    """Opens the cameras of the variant like a session, reads for a few seconds
    and prints the effective FPS per camera."""
    import time

    from . import paths
    from .common.settings_store import SettingsStore
    from .dual.settings import DualSettings
    from .hardware import camera_specs, make_camera_manager
    from .single.settings import SingleSettings

    model = DualSettings if args.variant == "dual" else SingleSettings
    settings = SettingsStore(paths.settings_file(args.variant), model).current
    manager = make_camera_manager(fake=args.fake)
    specs = camera_specs(args.variant, settings)
    print(f"{'fake' if args.fake else 'real'} cameras: {len(manager.list_cameras())} found")
    for spec in specs:
        cam, cfg = spec.device, spec.config
        res = f"{cfg.resolution[0]}x{cfg.resolution[1]}" if cfg.resolution else "auto"
        print(f"  role {spec.role}: [{cam.backend}] id={cam.id} {cam.name}, requested {res}@{cfg.fps or 'auto'}fps")

    try:
        lease = manager.acquire("camera-check", specs)
    except Exception as exc:  # pseyepy raises bare exceptions (e.g. index not present)
        print(f"could not open cameras: {exc}", file=sys.stderr)
        return 1

    for role, mode in lease.modes.items():
        print(f"  role {role} opened at {mode.width}x{mode.height}@{mode.fps}fps")
    with lease:
        frames = 0
        shape = None
        start = time.perf_counter()
        while time.perf_counter() - start < args.seconds:
            result = lease.read_all()
            shape = {role: frame.shape for role, (frame, _t) in result.items()}
            frames += 1
        elapsed = time.perf_counter() - start
    print(f"read {frames} frame sets in {elapsed:.1f}s -> {frames / elapsed:.1f} fps, shapes {shape}")
    return 0


def _serve(args) -> int:
    import uvicorn

    from .api.app import create_app
    from .api.lifecycle import graceful_shutdown, watch_stdin
    from .api.state import AppState

    if args.fake:
        print(f"fake cameras - data in {paths.use_fake_data_dir()}", flush=True)
    state = AppState.create(fake=args.fake)
    # Only reachable locally - the app runs on the same machine. The timeout is a
    # safety net: connections still open after it are cut.
    config = uvicorn.Config(create_app(state), host="127.0.0.1", port=args.port, log_level=args.log_level,
                            timeout_graceful_shutdown=3)
    server = uvicorn.Server(config)
    if args.watch_stdin:
        watch_stdin(sys.stdin.buffer, lambda: graceful_shutdown(state, server))
    server.run()
    return 0


def _openapi(args) -> int:
    import json
    from pathlib import Path

    from .api.app import create_app
    from .api.state import AppState

    # Fake cameras: the schema does not depend on the hardware, and it should
    # also be generatable on machines without pseyepy/cameras
    schema = create_app(AppState.create(fake=True)).openapi()
    Path(args.out).write_text(json.dumps(schema, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {args.out}")
    return 0


def _all_setups(variants) -> list[tuple[str, dict]]:
    from . import setups

    for variant in paths.VARIANTS:
        setups.migrate_flat_layout(variant)  # data from before setups existed -> setup "Default"
    return [(v, s) for v in variants for s in setups.list_setups(v)]


def _setup_line(number: int | None, variant: str, setup: dict) -> str:
    from . import setups

    marks = [] if setups.is_calibrated(variant, setup["id"]) else ["not calibrated"]
    if setups.active_id(variant) == setup["id"]:
        marks.append("active in the app")
    start = f"  {number}) " if number is not None else "  "
    return f"{start}{variant:<7}{setup['name']}" + (f"  ({', '.join(marks)})" if marks else "")


def _setups(args) -> int:
    if args.fake:
        paths.use_fake_data_dir()
    found = _all_setups(paths.VARIANTS)
    print(f"{len(found)} setup(s)")
    for variant, setup in found:
        print(_setup_line(None, variant, setup))
    return 0


def _choose_setup(variants, wanted: str | None) -> tuple[str, dict] | None:
    """--setup by name/id, otherwise a menu; without a terminal the active setup
    of the given variant. Problems are printed, the result is then None."""
    from . import setups

    found = _all_setups(variants)
    if wanted is not None:
        matches = setups.find(wanted, variants)
        if len(matches) == 1:
            return matches[0]
        if matches:
            print(f"setup {wanted!r} exists in both variants - use 'track dual' or 'track single'", file=sys.stderr)
        else:
            print(f"unknown setup {wanted!r}. Available:", file=sys.stderr)
            for variant, setup in found:
                print(_setup_line(None, variant, setup), file=sys.stderr)
        return None
    if not found:
        print("no setup yet - create one in the app first", file=sys.stderr)
        return None
    active = [i for i, (v, s) in enumerate(found) if setups.active_id(v) == s["id"]]
    if not sys.stdin.isatty():
        if len(variants) == 1 and active:
            return found[active[0]]
        print("no terminal to ask in - choose the variant and setup: track dual --setup NAME", file=sys.stderr)
        return None
    if len(found) == 1:
        return found[0]
    print("Setups:")
    for i, (variant, setup) in enumerate(found):
        print(_setup_line(i + 1, variant, setup))
    default = active[0] + 1 if active else None
    prompt = f"Which setup? [{default}] " if default else "Which setup? "
    while True:
        try:
            answer = input(prompt).strip() or str(default)
        except (EOFError, KeyboardInterrupt):
            print()
            return None
        if answer.isdigit() and 1 <= int(answer) <= len(found):
            return found[int(answer) - 1]
        matches = setups.find(answer, variants)
        if len(matches) == 1:
            return matches[0]
        print(f"enter a number from 1 to {len(found)} or a unique name")


def _track(args) -> int:
    """Same session as in the app, just without UI: settings/calibration of the
    chosen setup, UDP to its target, one status line per second."""
    import time

    from .api.state import AppState

    if args.fake:
        paths.use_fake_data_dir()
    choice = _choose_setup((args.variant,) if args.variant else paths.VARIANTS, args.setup)
    if choice is None:
        return 1
    variant, setup = choice
    paths.use_setup(variant, setup["id"])
    state = AppState.create(fake=args.fake)
    session = state.sessions.start(variant, "track")
    print(f"tracking {variant}, setup '{setup['name']}'{' with fake cameras' if args.fake else ''} - Ctrl+C to stop")
    start = time.monotonic()
    try:
        while args.seconds is None or time.monotonic() - start < args.seconds:
            time.sleep(1.0)
            st = session.status()
            if st["state"] == "error":
                print(f"error: {st['error']}", file=sys.stderr)
                return 1
            if st["state"] != "running":
                continue
            r = session.result
            fps = " ".join(f"{role}={v:.0f}" for role, v in st["fps"].items())
            pos = "no position" if r.send is None else "X{:.1f} Y{:.1f} Z{:.1f}".format(*r.send)
            yaw = f" yaw {r.yaw_deg:.0f}" if r.yaw_deg is not None else ""
            warn = f" | {'; '.join(st['warnings'])}" if st["warnings"] else ""
            print(f"[{fps} fps] {pos}{yaw} | sent {st['packets_sent']}{warn}")
    except KeyboardInterrupt:
        pass
    finally:
        state.sessions.shutdown()
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m ps3eye")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("cameras", help="list cameras of all backends")
    p.add_argument("--fake", action="store_true", help="synthetic cameras instead of real devices")
    p.set_defaults(func=_cameras)

    p = sub.add_parser("camera-check", help="open the cameras of a variant and measure fps")
    p.add_argument("variant", choices=["single", "dual"], nargs="?", default="dual")
    p.add_argument("--fake", action="store_true", help="synthetic cameras instead of real devices")
    p.add_argument("--seconds", type=float, default=3.0)
    p.set_defaults(func=_camera_check)

    p = sub.add_parser("serve", help="run the backend for the desktop app")
    p.add_argument("--fake", action="store_true", help="synthetic cameras instead of real devices")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--log-level", default="info", choices=["debug", "info", "warning", "error"])
    p.add_argument("--watch-stdin", action="store_true",
                   help="shut down cleanly when stdin closes (the desktop app passes a pipe)")
    p.set_defaults(func=_serve)

    p = sub.add_parser("openapi", help="write the OpenAPI schema (source of the UI's TypeScript types)")
    p.add_argument("--out", required=True)
    p.set_defaults(func=_openapi)

    p = sub.add_parser("setups", help="list the setups of both variants")
    p.add_argument("--fake", action="store_true", help="the setups used with synthetic cameras")
    p.set_defaults(func=_setups)

    p = sub.add_parser("track", help="run tracking without UI (sends UDP like the app)")
    p.add_argument("variant", choices=["single", "dual"], nargs="?", help="default: choose from both")
    p.add_argument("--setup", help="name or id of the setup (default: asks; the app's active setup stays unchanged)")
    p.add_argument("--fake", action="store_true", help="synthetic cameras instead of real devices")
    p.add_argument("--seconds", type=float, default=None, help="stop after N seconds (default: until Ctrl+C)")
    p.set_defaults(func=_track)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
