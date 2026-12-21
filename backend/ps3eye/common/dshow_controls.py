"""Image controls of Windows cameras, straight from the DirectShow driver.

OpenCV can neither tell a control's range nor its auto capability and silently
drops rejected values. IAMVideoProcAmp/IAMCameraControl report per device what
exists (range, step, default, auto/manual) and answer every change with a
result. Values are in the camera's own units.

The device index is the position in the DirectShow device list - the same index
OpenCV opens with CAP_DSHOW. Changes work while the camera is streaming.
"""

import ctypes
import logging
import sys
import uuid
from contextlib import contextmanager
from ctypes import POINTER, byref, c_long, c_void_p

from .camera import CameraControls, Control

log = logging.getLogger(__name__)

FLAG_AUTO = 1
FLAG_MANUAL = 2


def _guid(text: str):
    return (ctypes.c_ubyte * 16).from_buffer_copy(uuid.UUID(text).bytes_le)


_CLSID_SYSTEM_DEVICE_ENUM = _guid("62BE5D10-60EB-11d0-BD3B-00A0C911CE86")
_IID_CREATE_DEV_ENUM = _guid("29840822-5B84-11D0-BD3B-00A0C911CE86")
_CATEGORY_VIDEO_INPUT = _guid("860BB310-5D01-11d0-BD3B-00A0C911CE86")
_IID_BASE_FILTER = _guid("56A86895-0AD4-11CE-B03A-0020AF0BA770")
_IID_VIDEO_PROC_AMP = _guid("C6E13360-30AC-11d0-A18C-00A0C9118956")
_IID_CAMERA_CONTROL = _guid("C6E13370-30AC-11d0-A18C-00A0C9118956")

# control name -> (interface, property id in that interface)
_PROPERTIES = {
    "exposure": (_IID_CAMERA_CONTROL, 4),
    "gain": (_IID_VIDEO_PROC_AMP, 9),
    "white_balance": (_IID_VIDEO_PROC_AMP, 7),
}


def _method(obj, index: int, *argtypes):
    """COM method number index of the object's vtable (HRESULT as a plain number)."""
    vtable = ctypes.cast(ctypes.cast(obj, POINTER(c_void_p))[0], POINTER(c_void_p))
    return ctypes.WINFUNCTYPE(c_long, c_void_p, *argtypes)(vtable[index])


def _release(obj) -> None:
    if obj:
        _method(obj, 2)(obj)


@contextmanager
def _com():
    ole32 = ctypes.WinDLL("ole32")
    ole32.CoInitialize.argtypes = [c_void_p]
    ole32.CoInitialize.restype = c_long
    initialized = ole32.CoInitialize(None) >= 0  # negative: thread already uses another COM mode
    try:
        yield ole32
    finally:
        if initialized:
            ole32.CoUninitialize()


def _bind_filter(ole32, index: int):
    """The device's filter object, None if there is no such device."""
    create = ole32.CoCreateInstance
    create.argtypes = [c_void_p, c_void_p, ctypes.c_ulong, c_void_p, POINTER(c_void_p)]
    create.restype = c_long
    dev_enum, enum, moniker, filt = c_void_p(), c_void_p(), c_void_p(), c_void_p()
    try:
        if create(_CLSID_SYSTEM_DEVICE_ENUM, None, 1, _IID_CREATE_DEV_ENUM, byref(dev_enum)) != 0:
            return None
        make_enum = _method(dev_enum, 3, c_void_p, POINTER(c_void_p), ctypes.c_ulong)
        if make_enum(dev_enum, ctypes.addressof(_CATEGORY_VIDEO_INPUT), byref(enum), 0) != 0 or not enum:
            return None
        fetched = ctypes.c_ulong()
        for _ in range(index + 1):
            _release(moniker)
            moniker = c_void_p()
            next_item = _method(enum, 3, ctypes.c_ulong, POINTER(c_void_p), POINTER(ctypes.c_ulong))
            if next_item(enum, 1, byref(moniker), byref(fetched)) != 0 or not fetched.value:
                return None
        bind = _method(moniker, 8, c_void_p, c_void_p, c_void_p, POINTER(c_void_p))
        if bind(moniker, None, None, ctypes.addressof(_IID_BASE_FILTER), byref(filt)) != 0:
            return None
        return filt
    finally:
        for obj in (moniker, enum, dev_enum):
            _release(obj)


def _interface(filt, iid):
    iface = c_void_p()
    if _method(filt, 0, c_void_p, POINTER(c_void_p))(filt, ctypes.addressof(iid), byref(iface)) != 0:
        return None
    return iface


def to_control(minimum: int, maximum: int, step: int, default: int, caps: int) -> Control | None:
    """GetRange result -> Control; None if the driver offers neither auto nor manual."""
    if not caps & (FLAG_AUTO | FLAG_MANUAL):
        return None
    return Control(minimum, maximum, step, default, can_auto=bool(caps & FLAG_AUTO),
                   can_manual=bool(caps & FLAG_MANUAL))


def _read_control(iface, prop: int) -> Control | None:
    values = [c_long() for _ in range(5)]
    get_range = _method(iface, 3, c_long, *[POINTER(c_long)] * 5)
    if get_range(iface, prop, *[byref(v) for v in values]) != 0:
        return None
    return to_control(*[v.value for v in values])


def read_controls(index: int) -> CameraControls:
    """What the device reports - no controls if it reports nothing or the query fails."""
    if sys.platform != "win32":
        return CameraControls()
    found = {}
    try:
        with _com() as ole32:
            filt = _bind_filter(ole32, index)
            if filt is None:
                return CameraControls()
            try:
                for name, (iid, prop) in _PROPERTIES.items():
                    iface = _interface(filt, iid)
                    if iface is not None:
                        found[name] = _read_control(iface, prop)
                        _release(iface)
            finally:
                _release(filt)
    except OSError as exc:
        log.warning("could not query the controls of camera %s: %s", index, exc)
        return CameraControls()
    return CameraControls(**found)


def set_control(index: int, name: str, value: int, auto: bool) -> str | None:
    """Sets a control. Returns None on success, otherwise the reason."""
    if sys.platform != "win32":
        return "not supported on this system"
    iid, prop = _PROPERTIES[name]
    try:
        with _com() as ole32:
            filt = _bind_filter(ole32, index)
            if filt is None:
                return "device not found"
            try:
                iface = _interface(filt, iid)
                if iface is None:
                    return "control not available"
                try:
                    flag = FLAG_AUTO if auto else FLAG_MANUAL
                    result = _method(iface, 4, c_long, c_long, c_long)(iface, prop, value, flag)
                finally:
                    _release(iface)
            finally:
                _release(filt)
    except OSError as exc:
        return str(exc)
    return None if result == 0 else f"driver rejected the value (0x{result & 0xFFFFFFFF:08x})"
