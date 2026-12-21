"""Shared state of the backend process: settings stores of both variants,
the camera manager, the running session and the event channel to the UI. One
instance per app, reachable via app.state (tests build their own with fake
cameras)."""

from dataclasses import dataclass, field
from enum import Enum

from .. import paths, setup_status, setups
from ..common.camera_manager import CameraManager
from ..common.settings_store import SettingsStore
from ..common.udp_monitor import UdpMonitor
from ..dual.settings import DualSettings
from ..hardware import make_camera_manager
from ..sessions.base import SessionContext
from ..sessions.manager import SessionManager
from ..single.settings import SingleSettings
from ..unity.build import UnityBuilder
from .camera_sync import sync_dual, sync_single
from .events import EventHub


class Variant(str, Enum):
    single = "single"
    dual = "dual"


SETTINGS_MODELS = {Variant.single: SingleSettings, Variant.dual: DualSettings}


@dataclass
class AppState:
    cameras: CameraManager
    fake: bool = False
    stores: dict[Variant, SettingsStore] = field(default_factory=dict)
    events: EventHub = field(default_factory=EventHub)
    sessions: SessionManager = field(init=False)
    udp_monitor: UdpMonitor = field(init=False)
    unity_builder: UnityBuilder = field(default_factory=UnityBuilder)

    def __post_init__(self):
        self.sessions = SessionManager(
            SessionContext(cameras=self.cameras, stores=self.stores, events=self.events, fake=self.fake)
        )
        self.udp_monitor = UdpMonitor(self.events.publish)
        # Report every settings change (no matter where from) to the UI - open
        # views then reload instead of showing stale values.
        for variant, store in self.stores.items():
            store.subscribe(
                lambda _old, _new, v=variant: self.events.publish({"type": "settings", "variant": v.value})
            )
        for variant, store in self.stores.items():
            # changed marker colours/zones/rig ... count as done in the overview
            store.subscribe(lambda old, new, v=variant, st=store: st.switching
                            or setup_status.note_settings_change(v.value, old, new))
        scene = getattr(self.cameras, "fake_single_scene", None)
        if scene is not None and Variant.single in self.stores:
            # the fake rig follows the configured geometry (rig editor shows the effect immediately)
            self.stores[Variant.single].subscribe(lambda _old, new: scene.set_rig(new.rig.leds))
        # Known camera selected -> copy its intrinsics from another setup
        if Variant.dual in self.stores:
            self.stores[Variant.dual].subscribe(self._on_dual_settings)
            sync_dual(self)
        if Variant.single in self.stores:
            self.stores[Variant.single].subscribe(self._on_single_settings)
            sync_single(self)

    def _on_dual_settings(self, old, new):
        if not self.stores[Variant.dual].switching and any(
                getattr(old, k).device != getattr(new, k).device or getattr(old, k).resolution != getattr(new, k).resolution
                for k in ("camera_a", "camera_b")):
            sync_dual(self)

    def _on_single_settings(self, old, new):
        if not self.stores[Variant.single].switching and (
                old.camera.device != new.camera.device or old.camera.resolution != new.camera.resolution):
            sync_single(self)

    @classmethod
    def create(cls, fake: bool = False) -> "AppState":
        for v in SETTINGS_MODELS:
            setups.migrate_flat_layout(v.value)  # data from before setups existed -> setup "Default"
        stores = {v: SettingsStore(paths.settings_file(v.value), m) for v, m in SETTINGS_MODELS.items()}
        return cls(cameras=make_camera_manager(fake=fake), fake=fake, stores=stores)
