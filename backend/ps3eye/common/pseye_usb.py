"""Determine the USB port of the PS3 Eyes - as a stable identifier per camera.

The PS3 Eye has no serial number; it can only be told apart by the USB port
it is plugged into ("bus 1, port 3.2"). pseyepy numbers the cameras in the
order of libusb_get_device_list (filtered by the PS3 Eye's vendor/product) -
the same list is queried here via the libusb-1.0.dll shipped with pseyepy,
so index and port match.

Consequence: a camera counts as "the same" as long as it stays in the same
port. If two PS3 Eyes are swapped between ports, they swap identities for the app.
"""

import ctypes
import sys
from pathlib import Path

VENDOR_ID = 0x1415
PRODUCT_ID = 0x2000


class _DeviceDescriptor(ctypes.Structure):
    _fields_ = [
        ("bLength", ctypes.c_uint8), ("bDescriptorType", ctypes.c_uint8), ("bcdUSB", ctypes.c_uint16),
        ("bDeviceClass", ctypes.c_uint8), ("bDeviceSubClass", ctypes.c_uint8),
        ("bDeviceProtocol", ctypes.c_uint8), ("bMaxPacketSize0", ctypes.c_uint8),
        ("idVendor", ctypes.c_uint16), ("idProduct", ctypes.c_uint16), ("bcdDevice", ctypes.c_uint16),
        ("iManufacturer", ctypes.c_uint8), ("iProduct", ctypes.c_uint8), ("iSerialNumber", ctypes.c_uint8),
        ("bNumConfigurations", ctypes.c_uint8),
    ]


def format_port(bus: int, ports: list[int]) -> str:
    """Identifier like on Linux (sysfs): "usb:1-3.2" = bus 1, port 3, behind it hub port 2."""
    return f"usb:{bus}-{'.'.join(str(p) for p in ports)}" if ports else f"usb:{bus}"


def port_label(path: str) -> str:
    """Display: "usb:1-3.2" -> "USB 1-3.2"."""
    return path.replace("usb:", "USB ", 1)


def _load_libusb():
    try:
        import pseyepy
    except ImportError:
        return None
    name = "libusb-1.0.dll" if sys.platform == "win32" else "libusb-1.0.so"
    for candidate in (Path(pseyepy.__file__).parent / "_libs" / name, Path(name)):
        try:
            return ctypes.CDLL(str(candidate))
        except OSError:
            continue
    return None


def pseye_ports() -> list[str] | None:
    """USB port per PS3 Eye in pseyepy order; None if libusb cannot be
    queried (then the index remains the identifier)."""
    lib = _load_libusb()
    if lib is None:
        return None
    ctx = ctypes.c_void_p()
    if lib.libusb_init(ctypes.byref(ctx)) != 0:
        return None
    devices = ctypes.POINTER(ctypes.c_void_p)()
    lib.libusb_get_device_list.restype = ctypes.c_ssize_t
    try:
        count = lib.libusb_get_device_list(ctx, ctypes.byref(devices))
        if count < 0:
            return None
        ports = []
        try:
            for i in range(count):
                dev = ctypes.c_void_p(devices[i])
                desc = _DeviceDescriptor()
                if lib.libusb_get_device_descriptor(dev, ctypes.byref(desc)) != 0:
                    continue
                if (desc.idVendor, desc.idProduct) != (VENDOR_ID, PRODUCT_ID):
                    continue
                buf = (ctypes.c_uint8 * 8)()
                n = lib.libusb_get_port_numbers(dev, buf, len(buf))
                ports.append(format_port(lib.libusb_get_bus_number(dev), list(buf[:max(n, 0)])))
        finally:
            lib.libusb_free_device_list(devices, 1)
        return ports
    finally:
        lib.libusb_exit(ctx)
