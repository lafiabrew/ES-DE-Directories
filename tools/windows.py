"""Reach the Windows side from WSL. Elsewhere, only `notify` does something."""

import base64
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

# Windows of Edge and Chrome. A page in a window of its own has no browser name at the end of its title, unlike the person's windows.
BROWSER = r"""Add-Type @"
using System; using System.Collections.Generic; using System.Diagnostics; using System.Runtime.InteropServices; using System.Text;
public static class Browser {
  delegate bool Look(IntPtr window, IntPtr more);
  [DllImport("user32.dll")] static extern bool EnumWindows(Look look, IntPtr more);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] static extern int GetWindowText(IntPtr window, StringBuilder text, int size);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] static extern int GetClassName(IntPtr window, StringBuilder text, int size);
  [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr window);
  [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr window, out uint process);
  [DllImport("user32.dll")] public static extern bool ShowWindowAsync(IntPtr window, int how);
  [DllImport("user32.dll")] public static extern bool PostMessage(IntPtr window, uint message, IntPtr a, IntPtr b);
  [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr window);
  public static string Title(IntPtr window) { var text = new StringBuilder(500); GetWindowText(window, text, 500); return text.ToString(); }
  static bool Is(IntPtr window) {
    var name = new StringBuilder(99); GetClassName(window, name, 99);
    if (!IsWindowVisible(window) || name.ToString() != "Chrome_WidgetWin_1") return false;
    uint process; GetWindowThreadProcessId(window, out process);
    try { var program = Process.GetProcessById((int)process).ProcessName; return program == "msedge" || program == "chrome"; } catch { return false; }
  }
  public static bool IsPage(IntPtr window) { var title = Title(window); return Is(window) && !title.EndsWith("Edge") && !title.EndsWith("Chrome"); }
  public static List<IntPtr> All() { var all = new List<IntPtr>(); EnumWindows((window, more) => { if (Is(window)) all.Add(window); return true; }, IntPtr.Zero); return all; }
}
"@
"""
OPEN = r"""$before = [Browser]::All(); $front = [Browser]::GetForegroundWindow()
Start-Process {program} -ArgumentList '--profile-directory="{profile}"','--app={url}'
for ($look = 0; $look -lt 400; $look++) {{
  Start-Sleep -Milliseconds 50
  $new = [Browser]::All() | Where-Object {{ $before -notcontains $_ -and [Browser]::IsPage($_) -and [Browser]::Title($_) -match '{title}' }} | Select-Object -First 1
  if ($new) {{
    $took = [Browser]::GetForegroundWindow() -eq $new  # If the person has moved on by now, leave them there.
    [void][Browser]::ShowWindowAsync($new, 7); Start-Sleep -Milliseconds 300
    if ($took) {{ [void][Browser]::SetForegroundWindow($front) }}
    $new.ToInt64(); break
  }}
}}"""


def powershell(command, timeout=60):
    return subprocess.run(["powershell.exe", "-NoProfile", "-Command", command], stdin=subprocess.DEVNULL, capture_output=True,
                          text=True, errors="replace", timeout=timeout).stdout.strip()


def linux_path(windows):
    return Path(subprocess.run(["wslpath", "-u", windows], capture_output=True, text=True, check=True).stdout.strip())


def notify(title, text):
    """Show a notification. It's a courtesy, so nothing stops if it fails."""
    if not shutil.which("powershell.exe"):
        if shutil.which("notify-send"):
            with contextlib.suppress(OSError, subprocess.SubprocessError):
                subprocess.run(["notify-send", "--app-name=ROMs", "--", title, text], capture_output=True, timeout=10)
        return
    lines = "".join(f"<text>{escape(line)}</text>" for line in (title, text))
    xml = f'<toast duration="long"><visual><binding template="ToastGeneric">{lines}</binding></visual></toast>'
    with contextlib.suppress(OSError, subprocess.SubprocessError):
        powershell(TOAST.format(xml=xml.replace("'", "''"), sender=SENDER))


def browser(command):
    """Run a command that uses the Browser class. Encoded, because the class is full of quotes."""
    text = base64.b64encode((BROWSER + command).encode("utf-16-le")).decode()
    with contextlib.suppress(OSError, subprocess.SubprocessError):
        return subprocess.run(["powershell.exe", "-NoProfile", "-EncodedCommand", text], stdin=subprocess.DEVNULL, capture_output=True,
                              text=True, errors="replace", timeout=60).stdout.strip()
    return ""


def open_minimized(program, profile, url, title):
    """Open a page in a minimized window of its own. Returns the window's number, or None if it wasn't found. `title` is a pattern."""
    number = browser(OPEN.format(program=program, profile=profile.replace("'", "''"), url=url, title=title))
    return int(number) if number.isdecimal() else None


def window_titles():
    """The title of every browser window, minimized ones too."""
    return browser("[Browser]::All() | ForEach-Object { [Browser]::Title($_) }")


def window_title(window):
    return browser(f"if ([Browser]::IsPage({window})) {{ [Browser]::Title({window}) }}")


def bring_up(window):
    browser(f"if ([Browser]::IsPage({window})) {{ [void][Browser]::ShowWindowAsync({window}, 9) }}")


def minimize(window):
    browser(f"if ([Browser]::IsPage({window})) {{ [void][Browser]::ShowWindowAsync({window}, 7) }}")


def close(window):
    browser(f"if ([Browser]::IsPage({window})) {{ [void][Browser]::PostMessage({window}, 0x10, [IntPtr]::Zero, [IntPtr]::Zero) }}")
