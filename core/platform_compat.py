# core/platform_compat.py
# One place for every OS-specific call the controller needs.
# Windows branches are the code that already worked, moved here unchanged.
import itertools
import os
import subprocess
import sys
import threading

IS_WIN = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"
IS_LINUX = sys.platform.startswith("linux")

UI_FONT = "Segoe UI" if IS_WIN else ("Helvetica Neue" if IS_MAC else "DejaVu Sans")

if IS_WIN:
    import ctypes
    import win32api
    import win32con
    import win32gui

_HAVE_PYOBJC = False
if IS_MAC:
    try:
        import Quartz
        from AppKit import NSApplication, NSColor, NSRunningApplication
        _HAVE_PYOBJC = True
    except Exception as e:
        print(f"[platform_compat] pyobjc missing ({e}). Run: pip install -r requirements-mac.txt")

_overlay_seq = itertools.count()


# ---------------------------------------------------------------- display

def dpi_scale() -> float:
    if IS_WIN:
        try:
            hdc = ctypes.windll.user32.GetDC(0)
            dpi = ctypes.windll.gdi32.GetDeviceCaps(hdc, 88)
            ctypes.windll.user32.ReleaseDC(0, hdc)
            return max(1.0, dpi / 96.0)
        except Exception:
            return 1.0
    return 1.0  # Tk on macOS already works in points


def screen_size():
    if IS_WIN:
        try:
            u = ctypes.windll.user32
            return u.GetSystemMetrics(0), u.GetSystemMetrics(1)
        except Exception:
            pass
    try:
        import pyautogui
        s = pyautogui.size()
        return int(s[0]), int(s[1])
    except Exception:
        return 1920, 1080


# ---------------------------------------------------------------- overlays

def overlay_bg(key_color: str) -> str:
    """Background colour for an overlay window and its canvas."""
    return "systemTransparent" if IS_MAC else key_color


def make_overlay(win, key_color: str, toolwindow: bool = True) -> bool:
    """Make a Tk Toplevel transparent, click-through and non-activating.
    Safe to call repeatedly; call it again right after deiconify().
    The window and its canvas must use overlay_bg(key_color) as background."""
    if IS_WIN:
        try:
            try:
                win.wm_attributes("-transparentcolor", key_color)
            except Exception:
                pass
            hwnd = win.winfo_id()
            styles = win32gui.GetWindowLong(hwnd, win32con.GWL_EXSTYLE)
            add = (win32con.WS_EX_LAYERED | win32con.WS_EX_TRANSPARENT
                   | win32con.WS_EX_NOACTIVATE)
            if toolwindow:
                add |= win32con.WS_EX_TOOLWINDOW
            win32gui.SetWindowLong(hwnd, win32con.GWL_EXSTYLE, styles | add)
            r, g, b = win.winfo_rgb(key_color)
            colorkey = win32api.RGB(r // 256, g // 256, b // 256)
            win32gui.SetLayeredWindowAttributes(hwnd, colorkey, 0, win32con.LWA_COLORKEY)
            return True
        except Exception as e:
            print(f"[platform_compat] overlay style error: {e}")
            return False
    if IS_MAC:
        return _mac_overlay(win)
    return False


def _mac_overlay(win) -> bool:
    if not _HAVE_PYOBJC:
        return False
    try:
        win.wm_attributes("-transparent", True)
        win.configure(bg="systemTransparent")
        win.wm_attributes("-topmost", True)

        tag = getattr(win, "_uc_tag", None)
        if tag is None:
            tag = f"uc-overlay-{next(_overlay_seq)}"
            win._uc_tag = tag
        win.title(tag)
        win.update_idletasks()

        nswin = None
        for w in NSApplication.sharedApplication().windows():
            if str(w.title()) == tag:
                nswin = w
                break
        if nswin is None:
            print(f"[platform_compat] could not find NSWindow for {tag}")
            return False

        nswin.setOpaque_(False)
        nswin.setBackgroundColor_(NSColor.clearColor())
        nswin.setHasShadow_(False)
        nswin.setIgnoresMouseEvents_(True)
        nswin.setLevel_(1000)  # screen-saver level: above fullscreen slideshows
        # CanJoinAllSpaces | Stationary | IgnoresCycle | FullScreenAuxiliary
        nswin.setCollectionBehavior_((1 << 0) | (1 << 4) | (1 << 6) | (1 << 8))
        return True
    except Exception as e:
        print(f"[platform_compat] mac overlay error: {e}")
        return False


# ---------------------------------------------------------------- foreground app / window

def frontmost_app():
    """Returns (name, token). token is an hwnd on Windows, a pid on macOS."""
    if IS_WIN:
        try:
            hwnd = win32gui.GetForegroundWindow()
            if hwnd:
                return win32gui.GetWindowText(hwnd), hwnd
        except Exception:
            pass
        return "", None
    if IS_MAC and _HAVE_PYOBJC:
        # Window list is accurate without a running AppKit run loop;
        # NSWorkspace.frontmostApplication can go stale in a Tk process.
        try:
            opts = Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements
            for w in Quartz.CGWindowListCopyWindowInfo(opts, Quartz.kCGNullWindowID) or []:
                if w.get("kCGWindowLayer", 1) == 0 and w.get("kCGWindowAlpha", 1) > 0:
                    return str(w.get("kCGWindowOwnerName", "")), int(w["kCGWindowOwnerPID"])
        except Exception:
            pass
    return "", None


def foreground_token():
    return frontmost_app()[1]


def foreground_target(own_title: str = ""):
    """Token of the foreground window that is not our own, else None."""
    name, token = frontmost_app()
    if token is None:
        return None
    if IS_WIN:
        if name == own_title:
            return None
        try:
            if win32gui.GetClassName(token) in ("TkTopLevel", "Tk", "TkChild"):
                return None
        except Exception:
            return None
        return token
    if IS_MAC:
        return None if token == os.getpid() else token
    return None


def activate(token):
    if not token:
        return
    if IS_WIN:
        try:
            if win32gui.GetForegroundWindow() != token:
                win32gui.SetForegroundWindow(token)
        except Exception as e:
            print(f"Focus error: {e}")
    elif IS_MAC and _HAVE_PYOBJC:
        try:
            if frontmost_app()[1] == token:
                return
            app = NSRunningApplication.runningApplicationWithProcessIdentifier_(token)
            if app is not None:
                app.activateWithOptions_(2)  # NSApplicationActivateIgnoringOtherApps
        except Exception as e:
            print(f"Focus error: {e}")


def session_locked() -> bool:
    if IS_MAC and _HAVE_PYOBJC:
        try:
            d = Quartz.CGSessionCopyCurrentDictionary()
            return bool(d and d.get("CGSSessionScreenIsLocked", 0))
        except Exception:
            return False
    return False


# ---------------------------------------------------------------- dialogs / permissions

def alert(title: str, message: str):
    """Non-blocking alert box."""
    def run():
        try:
            if IS_WIN:
                ctypes.windll.user32.MessageBoxW(0, message, title, 0x10 | 0x1000)
            elif IS_MAC:
                subprocess.run(
                    ["osascript",
                     "-e", "on run argv",
                     "-e", "display alert (item 1 of argv) message (item 2 of argv) as critical",
                     "-e", "end run",
                     str(title), str(message)],
                    timeout=300,
                )
            else:
                print(f"[ALERT] {title}: {message}")
        except Exception as e:
            print(f"[ALERT] {title}: {message} ({e})")
    threading.Thread(target=run, daemon=True).start()


def warn_if_missing_permissions():
    if not IS_MAC:
        return
    try:
        from ApplicationServices import AXIsProcessTrusted
        if not AXIsProcessTrusted():
            print("[platform_compat] Accessibility permission missing: clicks and keys will do nothing. "
                  "System Settings > Privacy & Security > Accessibility, add Terminal (or your launcher).")
    except Exception:
        pass