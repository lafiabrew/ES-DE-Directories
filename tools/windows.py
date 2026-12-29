"""Reach the Windows side from WSL. Elsewhere, these do nothing."""

import contextlib
import shutil
import subprocess
from pathlib import Path
from xml.sax.saxutils import escape

SENDER = r"{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe"  # Windows only shows notifications from apps it knows.
TOAST = """[void][Windows.UI.Notifications.ToastNotificationManager,Windows.UI.Notifications,ContentType=WindowsRuntime]
$xml = [Windows.Data.Xml.Dom.XmlDocument,Windows.Data.Xml.Dom,ContentType=WindowsRuntime]::new()
$xml.LoadXml('{xml}')
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('{sender}').Show([Windows.UI.Notifications.ToastNotification]::new($xml))"""


def powershell(command, timeout=60):
    return subprocess.run(["powershell.exe", "-NoProfile", "-Command", command], stdin=subprocess.DEVNULL, capture_output=True,
                          text=True, errors="replace", timeout=timeout).stdout.strip()


def linux_path(windows):
    return Path(subprocess.run(["wslpath", "-u", windows], capture_output=True, text=True, check=True).stdout.strip())


def notify(title, text):
    """Show a Windows notification. It's a courtesy, so nothing stops if it fails."""
    if not shutil.which("powershell.exe"):
        return
    lines = "".join(f"<text>{escape(line)}</text>" for line in (title, text))
    xml = f'<toast duration="long"><visual><binding template="ToastGeneric">{lines}</binding></visual></toast>'
    with contextlib.suppress(OSError, subprocess.SubprocessError):
        powershell(TOAST.format(xml=xml.replace("'", "''"), sender=SENDER))
