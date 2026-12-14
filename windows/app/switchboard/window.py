"""Switchboard as a desktop app: the account page in its own window (WebKit on macOS,
Edge WebView2 on Windows) instead of a browser tab.

The page is still served by the small loopback server in manager.py, bound to 127.0.0.1
with a random port and a per-run key, because Google's sign-in has to return to a
loopback address. Nothing listens once the window is closed.
"""
from __future__ import annotations

import os
import subprocess
import sys
import traceback

from . import __version__, manager, store

TITLE = "Switchboard"
WIN = sys.platform == "win32"
MAC = sys.platform == "darwin"
HERE = os.path.dirname(os.path.abspath(__file__))


def _message(text: str) -> None:
    try:
        if WIN:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, text, TITLE, 0x10)
        elif MAC:
            subprocess.run(["osascript", "-e", "on run argv", "-e",
                            'display alert "Switchboard" message (item 1 of argv) as critical', "-e", "end run", text])
    except Exception:
        pass
    print(text, file=sys.stderr)


_lock_file = None


def _single_instance() -> bool:
    """If Switchboard is already open, bring its window forward and return False."""
    global _lock_file
    if WIN:
        import ctypes
        ctypes.windll.kernel32.CreateMutexW(None, False, "Local\\Switchboard.SingleInstance")
        if ctypes.windll.kernel32.GetLastError() != 183:  # ERROR_ALREADY_EXISTS
            return True
        hwnd = ctypes.windll.user32.FindWindowW(None, TITLE)
        if hwnd:
            ctypes.windll.user32.ShowWindow(hwnd, 9)
            ctypes.windll.user32.SetForegroundWindow(hwnd)
        return False
    import fcntl
    try:
        _lock_file = open(store.data_dir() / ".switchboard-app.lock", "w")
        fcntl.flock(_lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        if MAC:
            subprocess.run(["osascript", "-e", 'tell application "System Events" to set frontmost of '
                            '(first process whose name is "Switchboard") to true'], capture_output=True)
        return False


def _dark_mode() -> bool:
    try:
        if WIN:
            import winreg
            k = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                               r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize")
            return winreg.QueryValueEx(k, "AppsUseLightTheme")[0] == 0
        if MAC:
            r = subprocess.run(["defaults", "read", "-g", "AppleInterfaceStyle"], capture_output=True, text=True)
            return r.stdout.strip() == "Dark"
    except Exception:
        pass
    return False


def run() -> None:
    if not _single_instance():
        return
    try:
        import webview
    except Exception as e:
        traceback.print_exc()
        _message("Switchboard can't open its window because the pywebview package is missing.\n\n"
                 f"Run the installer again, then try once more.\n\nDetails: {e}")
        sys.exit(1)
    if WIN:
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Linework.Switchboard")
        except Exception:
            pass
    if MAC:
        try:  # show "Switchboard", not "Python", in the menu bar and Dock
            from Foundation import NSBundle
            info = NSBundle.mainBundle().localizedInfoDictionary() or NSBundle.mainBundle().infoDictionary()
            info["CFBundleName"] = TITLE
        except Exception:
            pass

    manager.APP.app_mode = True
    link = manager.start()
    window = webview.create_window(
        TITLE, url=link, width=920, height=900, min_size=(620, 600),
        background_color="#0B0B0C" if _dark_mode() else "#FFFFFF")
    manager.APP.on_quit = window.destroy
    icon = os.path.join(HERE, "static", "icon.ico" if WIN else "icon.png")
    try:
        webview.start(gui="edgechromium" if WIN else None, icon=icon if os.path.isfile(icon) else None,
                      debug="--debug" in sys.argv)
    except Exception as e:
        traceback.print_exc()
        need = ("It needs Microsoft Edge WebView2, which comes with Windows 10 and 11." if WIN
                else "Run the installer again, then try once more.")
        _message(f"Switchboard couldn't open its window.\n\n{need}\n\nDetails: {e}")
    finally:
        manager.stop()
