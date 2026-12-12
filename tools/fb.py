# /// script
# requires-python = ">=3.9"
# dependencies = ["pyusb", "libusb-package"]
# ///
"""Minimal fastboot client for the DC-1 bootloader.

Usage: uv run tools/fb.py <argument>...

Each argument is a fastboot protocol command (getvar:unlocked, reboot) or
flash=<partition>=<file>, which sends the file unchanged and flashes it.
"""
import sys, time, usb.core, usb.util, libusb_package, usb.backend.libusb1
be = usb.backend.libusb1.get_backend(find_library=libusb_package.find_library)

def find():
    for dev in usb.core.find(find_all=True, backend=be):
        try:
            for cfg in dev:
                for intf in cfg:
                    if (intf.bInterfaceClass, intf.bInterfaceSubClass, intf.bInterfaceProtocol) == (0xff, 0x42, 0x03):
                        return dev, intf
        except usb.core.USBError:
            pass
    return None, None

deadline = time.time() + 25
dev = intf = None
while time.time() < deadline and dev is None:
    dev, intf = find()
    if dev is None:
        time.sleep(0.3)
if dev is None:
    sys.exit("no fastboot device")
print(f"found {dev.idVendor:04x}:{dev.idProduct:04x}", flush=True)
usb.util.claim_interface(dev, intf.bInterfaceNumber)
ep_out = next(e for e in intf if usb.util.endpoint_direction(e.bEndpointAddress) == usb.util.ENDPOINT_OUT)
ep_in = next(e for e in intf if usb.util.endpoint_direction(e.bEndpointAddress) == usb.util.ENDPOINT_IN)

def cmd(c, timeout_s):
    print(f"> {c}", flush=True)
    ep_out.write(c.encode(), timeout=5000)
    end = time.time() + timeout_s
    while time.time() < end:
        try:
            r = bytes(ep_in.read(256, timeout=2000)).decode(errors="replace")
        except usb.core.USBTimeoutError:
            continue
        print(f"< {r}", flush=True)
        if r[:4] in ("OKAY", "FAIL"):
            return r
    print("< (no final reply before timeout)", flush=True)
    return None

def flash(part, path):
    data = open(path, "rb").read()
    print(f"> download:{len(data):08x} ({path})", flush=True)
    ep_out.write(f"download:{len(data):08x}".encode(), timeout=5000)
    r = bytes(ep_in.read(256, timeout=10000)).decode(errors="replace")
    print(f"< {r}", flush=True)
    if not r.startswith("DATA") or int(r[4:12], 16) != len(data):
        sys.exit("device refused the download")
    for i in range(0, len(data), 1 << 20):
        ep_out.write(data[i:i + (1 << 20)], timeout=30000)
    r = bytes(ep_in.read(256, timeout=30000)).decode(errors="replace")
    print(f"< {r}", flush=True)
    if not r.startswith("OKAY"):
        sys.exit("download failed")
    r = cmd(f"flash:{part}", 60)
    if not (r or "").startswith("OKAY"):
        sys.exit("flash failed")

for c in sys.argv[1:]:
    if c.startswith("flash="):
        _, part, path = c.split("=", 2)
        flash(part, path)
    else:
        cmd(c, 80 if c.startswith("flashing") else 8)
