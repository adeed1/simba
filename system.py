"""PC controls. Used by both the no-brain commands and the AI brain."""
import os, platform, shutil, subprocess
from datetime import datetime
from pathlib import Path
from . import tool

def run(args, timeout=30):
    r = subprocess.run(args, capture_output=True, text=True, timeout=timeout,
                       errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if r.returncode:
        raise RuntimeError((r.stderr or r.stdout).strip()[:300] or f"exit code {r.returncode}")
    return r.stdout.strip()

def powershell(script):
    # Encoded, so quotes inside the script survive the Windows command line.
    import base64
    encoded = base64.b64encode(script.encode("utf-16-le")).decode()
    return run(["powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded])

def press(vk, times=1):
    import ctypes
    for _ in range(times):
        ctypes.windll.user32.keybd_event(vk, 0, 0, 0)
        ctypes.windll.user32.keybd_event(vk, 0, 2, 0)

def time_now():
    return datetime.now().strftime("It's %I:%M %p, %A %d %B %Y.")

def disk_space():
    total, _used, free = shutil.disk_usage(Path.home())
    return f"{free // 2**30} GB free of {total // 2**30} GB."

def pc_info():
    return f"{platform.system()} {platform.release()}, {disk_space()}"

def volume(action):
    keys = {"up": (0xAF, 5), "down": (0xAE, 5), "mute": (0xAD, 1)}
    if action not in keys:
        return "Say up, down or mute."
    press(*keys[action])
    return "Mute switched." if action == "mute" else f"Volume {action}."

def brightness(percent):
    value = max(10, min(100, int(str(percent).rstrip("% "))))
    powershell("(Get-WmiObject -Namespace root/WMI -Class WmiMonitorBrightnessMethods)"
               f".WmiSetBrightness(1,{value})")
    return f"Brightness set to {value} percent."

def lock():
    import ctypes
    ctypes.windll.user32.LockWorkStation()
    return "Locking."

def sleep():
    powershell("Add-Type -AssemblyName System.Windows.Forms;"
               "[System.Windows.Forms.Application]::SetSuspendState('Suspend',$false,$false)")
    return "Going to sleep."

def restart():
    run(["shutdown", "/r", "/t", "30"])
    return "Restarting in 30 seconds. Say cancel shutdown to stop."

def shut_down():
    run(["shutdown", "/s", "/t", "30"])
    return "Shutting down in 30 seconds. Say cancel shutdown to stop."

def cancel_shutdown():
    run(["shutdown", "/a"])
    return "Cancelled."

def screenshot():
    folder = Path.home() / "Pictures" / "Simba"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"screen_{datetime.now():%Y%m%d_%H%M%S}.png"
    quoted = str(path).replace("'", "''")
    powershell("Add-Type -AssemblyName System.Windows.Forms,System.Drawing;"
               "Add-Type 'using System.Runtime.InteropServices;public class D{[DllImport(\"user32.dll\")]"
               "public static extern bool SetProcessDPIAware();}';[D]::SetProcessDPIAware()|Out-Null;"
               "$b=[System.Windows.Forms.SystemInformation]::VirtualScreen;"
               "$i=New-Object System.Drawing.Bitmap $b.Width,$b.Height;"
               "[System.Drawing.Graphics]::FromImage($i).CopyFromScreen($b.Location,[System.Drawing.Point]::Empty,$b.Size);"
               f"$i.Save('{quoted}')")
    return f"Screenshot saved in Pictures, Simba folder: {path.name}"

def wifi_status():
    out = run(["netsh", "wlan", "show", "interfaces"])
    keep = [l.strip() for l in out.splitlines()
            if l.strip().split(" ")[0] in ("State", "SSID", "Signal")]
    return "\n".join(keep) or out[:400]

def ip_address():
    import socket
    addresses = sorted({a[4][0] for a in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)})
    return "This PC: " + ", ".join(addresses)

def open_settings():
    os.startfile("ms-settings:")
    return "Opened Settings."

TOOLS = [
    tool("time_now", "Current date and time", time_now),
    tool("pc_info", "Windows version and free disk space", pc_info),
    tool("disk_space", "Free disk space", disk_space),
    tool("volume", "Change volume", volume, {"action": "up, down or mute"}),
    tool("brightness", "Set laptop screen brightness", brightness, {"percent": "10 to 100"}),
    tool("lock_pc", "Lock the screen", lock),
    tool("sleep_pc", "Put the PC to sleep", sleep, risk="confirm"),
    tool("restart_pc", "Restart the PC", restart, risk="confirm"),
    tool("shut_down_pc", "Shut down the PC", shut_down, risk="confirm"),
    tool("cancel_shutdown", "Cancel a pending restart or shutdown", cancel_shutdown),
    tool("screenshot", "Save a screenshot", screenshot),
    tool("wifi_status", "Wi-Fi name and signal", wifi_status),
    tool("ip_address", "This PC's local IP address", ip_address),
    tool("open_settings", "Open Windows Settings", open_settings),
]
