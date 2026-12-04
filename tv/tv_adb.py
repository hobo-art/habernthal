#!/home/govind/.local/share/tcl-tv-control/.venv/bin/python
import os
import sys
from pathlib import Path
from adb_shell.adb_device import AdbDeviceTcp
from adb_shell.auth.sign_pythonrsa import PythonRSASigner

HOST = os.environ.get("TV_HOST", "192.168.0.204")
KEY = Path.home() / ".local/share/tcl-tv-control/adbkey"


def connect():
    signer = PythonRSASigner.FromRSAKeyPath(str(KEY))
    dev = AdbDeviceTcp(HOST, 5555, default_transport_timeout_s=15.0)
    dev.connect(rsa_keys=[signer], auth_timeout_s=10.0)
    return dev


def main():
    cmd = sys.argv[1]
    dev = connect()
    try:
        if cmd == "shell":
            print(dev.shell(" ".join(sys.argv[2:])))
        elif cmd == "screencap":
            out_path = Path(sys.argv[2])
            data = dev.shell("screencap -p", decode=False)
            out_path.write_bytes(data)
            print(f"Saved {len(data)} bytes to {out_path}")
        elif cmd == "ui":
            dev.shell("uiautomator dump /sdcard/ui.xml")
            print(dev.shell("cat /sdcard/ui.xml"))
        elif cmd == "launch":
            pkg = sys.argv[2]
            print(dev.shell(f"monkey -p {pkg} -c android.intent.category.LEANBACK_LAUNCHER 1 || monkey -p {pkg} -c android.intent.category.LAUNCHER 1"))
        elif cmd == "key":
            for k in sys.argv[2:]:
                dev.shell(f"input keyevent {k}")
        elif cmd == "tap":
            x, y = sys.argv[2], sys.argv[3]
            dev.shell(f"input tap {x} {y}")
        elif cmd == "text":
            txt = sys.argv[2].replace(" ", "%s")
            dev.shell(f"input text '{txt}'")
        elif cmd == "url":
            url = sys.argv[2]
            pkg = sys.argv[3] if len(sys.argv) > 3 else "com.phlox.tvwebbrowser"
            print(dev.shell(f"am start -a android.intent.action.VIEW -p {pkg} -d '{url}'"))
        elif cmd == "install":
            apk = Path(sys.argv[2]).expanduser().resolve()
            remote = f"/data/local/tmp/{apk.name}"
            dev.push(str(apk), remote)
            print(dev.shell(f"pm install -r '{remote}'", read_timeout_s=60.0))
            dev.shell(f"rm -f '{remote}'")
        else:
            print("Unknown cmd:", cmd, file=sys.stderr)
            sys.exit(2)
    finally:
        dev.close()


if __name__ == "__main__":
    main()
