# SPDX-License-Identifier: Apache-2.0 WITH Commons-Clause-1.0
# Copyright (c) 2026 Mohammad Monis Ahmed. All Rights Reserved.
# Commercial licensing required for paid products, hospital deployments, or SaaS.

import os
import shutil
import subprocess
import threading
import time
import tkinter as tk
from collections import deque

import pyautogui
import pyperclip

import os_config as config
import platform_compat as pc
from platform_compat import IS_WIN, IS_MAC, alert as show_alert_popup

if IS_WIN:
    import win32com.client
    import win32gui
    from send_input_keys import send_ctrl_combo, send_key, VK_C, VK_V, VK_RETURN
else:
    send_ctrl_combo = send_key = None
    VK_C = VK_V = VK_RETURN = None

Quartz = None
if IS_MAC:
    try:
        import Quartz
    except Exception:
        Quartz = None

MOD = "command" if IS_MAC else "ctrl"      # copy / paste / undo / new tab ...
FORBIDDEN_EXTS = ('.exe', '.bat', '.cmd', '.sh', '.vbs', '.ps1', '.msi', '.app', '.pkg', '.dmg', '.command')


class ComputerController:
    def __init__(self, ctx=None, tk_root=None):
        self.screen_width, self.screen_height = pyautogui.size()
        self.ctx = ctx
        self.tk_root = tk_root

        pyautogui.FAILSAFE = False
        pyautogui.PAUSE = 0

        self.use_ctypes = False
        if IS_WIN:
            try:
                import ctypes
                self.user32 = ctypes.windll.user32
                self.use_ctypes = True
                print("Using ctypes for faster mouse control on Windows")
            except Exception:
                print("ctypes not available, using pyautogui")

        self.is_dragging = False

        self.corner_threshold = config.failsafe_corner_px
        self.last_failsafe_check = 0
        self.failsafe_check_interval = config.failsafe_check_interval_s

        self.laser_head_rgb, self.laser_hex = config.parse_color_rgb(config.ppt_laser_color)
        self.laser_tail_rgb = (
            max(0, self.laser_head_rgb[0] // 6),
            max(0, self.laser_head_rgb[1] // 6),
            max(0, self.laser_head_rgb[2] // 6),
        )

        print(f"✓ Screen resolution: {self.screen_width}x{self.screen_height}")

        self.laser_root = None
        self.laser_canvas = None
        self.laser_dot = None
        self.laser_visible = False
        self._laser_ready = threading.Event()

        self.TRAIL_LENGTH = 20
        self.laser_trail_points = deque(maxlen=self.TRAIL_LENGTH)
        self.laser_trail_segments = []

        self._setup_laser_pointer()

    # ------------------------------------------------------------ helpers

    def _hk(self, *keys):
        try:
            pyautogui.hotkey(*keys, _pause=False)
        except Exception as e:
            print(f"Hotkey {'+'.join(keys)} error: {e}")

    def _press(self, key):
        try:
            pyautogui.press(key, _pause=False)
        except Exception as e:
            print(f"Press {key} error: {e}")

    def _combo(self, key, vk):
        if IS_WIN and send_ctrl_combo is not None:
            try:
                send_ctrl_combo(vk)
                return
            except Exception as e:
                print(f"SendInput {key} failed, using pyautogui fallback: {e}")
        self._hk(MOD, key)

    # ------------------------------------------------------------ mouse

    def point_movement(self, x, y):
        x = max(0, min(int(x), self.screen_width - 1))
        y = max(0, min(int(y), self.screen_height - 1))
        try:
            if self.use_ctypes:
                self.user32.SetCursorPos(x, y)
            elif IS_MAC and Quartz is not None:
                # macOS needs real "dragged" events while the button is down,
                # plain moves don't drag icons or selections.
                etype = Quartz.kCGEventLeftMouseDragged if self.is_dragging else Quartz.kCGEventMouseMoved
                ev = Quartz.CGEventCreateMouseEvent(None, etype, (x, y), Quartz.kCGMouseButtonLeft)
                Quartz.CGEventPost(Quartz.kCGHIDEventTap, ev)
            else:
                pyautogui.moveTo(x, y, _pause=False)
        except Exception as e:
            print(f"Mouse movement error: {e}")

    def left_click(self):
        try:
            pyautogui.click(_pause=False)
        except Exception as e:
            print(f"Left click error: {e}")

    def right_click(self):
        try:
            pyautogui.rightClick(_pause=False)
        except Exception as e:
            print(f"Right click error: {e}")

    def double_right_click(self):
        try:
            pyautogui.rightClick(_pause=False)
            pyautogui.rightClick(_pause=False)
        except Exception as e:
            print(f"Double right click error: {e}")

    def double_left_click(self):
        try:
            pyautogui.doubleClick(_pause=False)
        except Exception as e:
            print(f"Double left click error: {e}")

    def scroll(self, amount):
        try:
            pyautogui.scroll(amount, _pause=False)
        except Exception as e:
            print(f"Scroll error: {e}")

    def start_drag(self):
        try:
            if not self.is_dragging:
                pyautogui.mouseDown(_pause=False)
                self.is_dragging = True
        except Exception as e:
            print(f"Start drag error: {e}")

    def end_drag(self):
        try:
            if self.is_dragging:
                pyautogui.mouseUp(_pause=False)
                self.is_dragging = False
        except Exception as e:
            print(f"End drag error: {e}")

    # ------------------------------------------------------------ slides

    def right_slide(self):
        self._press("right")

    def left_slide(self):
        self._press("left")

    def start_slide(self):
        if IS_MAC:
            app = pc.frontmost_app()[0].lower()
            if "keynote" in app:
                self._hk("option", "command", "p")
            else:                                   # PowerPoint
                self._hk("command", "shift", "return")
        else:
            self._press("f5")

    def close_slide(self):
        self._press("escape")

    # ------------------------------------------------------------ editing shortcuts

    def copy(self):
        self._combo("c", VK_C)

    def paste(self):
        self._combo("v", VK_V)

    def cut(self):
        self._hk(MOD, "x")

    def undo(self):
        self._hk(MOD, "z")

    def redo(self):
        if IS_MAC:
            self._hk("command", "shift", "z")
        else:
            self._hk("ctrl", "y")

    def delete_selection(self):
        self._press("backspace" if IS_MAC else "delete")

    def select_all(self):
        self._hk(MOD, "a")

    # ------------------------------------------------------------ browser / window shortcuts

    def close_tab(self):
        self._hk(MOD, "w")

    def new_tab(self):
        self._hk(MOD, "t")

    def browser_back(self):
        if IS_MAC:
            self._hk("command", "[")
        else:
            self._hk("alt", "left")

    def forward(self):
        if IS_MAC:
            self._hk("command", "]")
        else:
            self._hk("alt", "right")

    def reload_page(self):
        self._hk(MOD, "r")

    def bookmark_page(self):
        self._hk(MOD, "d")

    def next_tab(self):
        self._hk("ctrl", "tab")                     # ctrl+tab is the tab switcher on macOS too

    def prev_tab(self):
        self._hk("ctrl", "shift", "tab")

    def next_window(self):
        self._hk("command" if IS_MAC else "alt", "tab")

    def prev_window(self):
        self._hk("command" if IS_MAC else "alt", "shift", "tab")

    def colaps(self):
        if IS_MAC:
            self._hk("command", "w")                # close window (not quit the app)
        else:
            self._hk("alt", "f4")

    def minimize_window(self):
        if IS_MAC:
            self._hk("command", "m")
        else:
            self._hk("win", "down")

    # ------------------------------------------------------------ file manager / editor / terminal

    def new_folder(self):
        self._hk(MOD, "shift", "n")

    def rename_item(self):
        self._press("return" if IS_MAC else "f2")

    def show_properties(self):
        if IS_MAC:
            self._hk("command", "i")
        else:
            self._hk("alt", "enter")

    def run_code(self):
        self._press("f5")

    def format_document(self):
        self._hk("shift", "alt", "f")

    def toggle_comment(self):
        self._hk(MOD, "/")

    def split_editor(self):
        self._hk(MOD, "\\")

    def save_all(self):
        try:
            pyautogui.keyDown(MOD, _pause=False)
            pyautogui.press('k', _pause=False)
            pyautogui.keyUp(MOD, _pause=False)
            pyautogui.press('s', _pause=False)
        except Exception as e:
            print(f"Save all error: {e}")

    def clear_terminal(self):
        self._hk("command" if IS_MAC else "ctrl", "k" if IS_MAC else "l")

    def terminal_interrupt(self):
        if IS_WIN and send_ctrl_combo is not None:
            try:
                send_ctrl_combo(VK_C)
                return
            except Exception as e:
                print(f"Interrupt error: {e}")
        self._hk("ctrl", "c")                       # ctrl+c in macOS terminals too

    def exit_terminal(self):
        self._hk("ctrl", "d")

    def search_selection(self):
        try:
            self.copy()
            time.sleep(0.1)
            import urllib.parse
            import webbrowser
            query = pyperclip.paste()
            if query:
                webbrowser.open("https://www.google.com/search?q=" + urllib.parse.quote(query))
        except Exception as e:
            print(f"Search selection error: {e}")

    # ------------------------------------------------------------ typing / focus

    def type_text(self, text):
        try:
            pyautogui.write(text, interval=0, _pause=False)
        except Exception as e:
            print(f"Type error: {e}")

    def press_enter(self):
        if IS_WIN and send_key is not None:
            try:
                send_key(VK_RETURN)
                return
            except Exception as e:
                print(f"SendInput Enter failed, using pyautogui fallback: {e}")
        self._press("return" if IS_MAC else "enter")

    def focus_window(self, token):
        pc.activate(token)

    # ------------------------------------------------------------ laser pointer

    def _setup_laser_pointer(self):
        if self.tk_root is None or not (IS_WIN or IS_MAC):
            return
        key = "#010101"
        bg = pc.overlay_bg(key)
        self.laser_root = tk.Toplevel(self.tk_root)
        self.laser_root.overrideredirect(True)
        self.laser_root.geometry(f"{self.screen_width}x{self.screen_height}+0+0")
        self.laser_root.attributes("-topmost", True)
        self.laser_root.config(bg=bg)

        self.laser_canvas = tk.Canvas(self.laser_root, bg=bg, highlightthickness=0)
        self.laser_canvas.pack(fill="both", expand=True)
        self.laser_dot = self.laser_canvas.create_oval(-20, -20, -10, -10, fill=self.laser_hex, outline=self.laser_hex)

        for _ in range(self.TRAIL_LENGTH):
            self.laser_trail_segments.append(self.laser_canvas.create_line(-10, -10, -10, -10, width=0))

        self.laser_root.update_idletasks()
        pc.make_overlay(self.laser_root, key)
        self.laser_root.withdraw()
        self.laser_visible = False
        self._laser_ready.set()

    def update_laser_pointer(self, x, y):
        if not (self.laser_root and self._laser_ready.is_set()):
            return

        if not self.laser_visible:
            self.laser_root.deiconify()
            pc.make_overlay(self.laser_root, "#010101")
            self.laser_visible = True

        self.laser_trail_points.append((x, y))
        self.laser_canvas.coords(self.laser_dot, -20, -10, -10, -10)

        if len(self.laser_trail_points) < 2:
            return

        head, tail = self.laser_head_rgb, self.laser_tail_rgb
        head_width, tail_width = 15, 2
        num_points = len(self.laser_trail_points)

        for i in range(len(self.laser_trail_segments)):
            if i < num_points - 1:
                start_point = self.laser_trail_points[i]
                end_point = self.laser_trail_points[i + 1]
                progress = (i + 1) / num_points
                r = int(tail[0] + (head[0] - tail[0]) * progress)
                g = int(tail[1] + (head[1] - tail[1]) * progress)
                b = int(tail[2] + (head[2] - tail[2]) * progress)
                self.laser_canvas.coords(self.laser_trail_segments[i], *start_point, *end_point)
                self.laser_canvas.itemconfig(
                    self.laser_trail_segments[i],
                    fill=f"#{r:02x}{g:02x}{b:02x}",
                    width=int(tail_width + (head_width - tail_width) * progress),
                )
            else:
                self.laser_canvas.coords(self.laser_trail_segments[i], -10, -10, -10, -10)

    def hide_laser_pointer(self):
        if self.laser_root and self._laser_ready.is_set():
            if self.laser_visible:
                self.laser_root.withdraw()
                self.laser_visible = False
            for segment_id in self.laser_trail_segments:
                self.laser_canvas.coords(segment_id, -10, -10, -10, -10)
            self.laser_trail_points.clear()

    def cleanup_laser(self):
        if self.laser_root:
            try:
                self.laser_root.destroy()
            except Exception:
                pass
            self.laser_root = None
            self.laser_visible = False

    # ------------------------------------------------------------ failsafe

    def check_for_manual_failsafe(self):
        current_time = time.time()
        if current_time - self.last_failsafe_check < self.failsafe_check_interval:
            return False
        self.last_failsafe_check = current_time
        try:
            x, y = pyautogui.position()
            t = self.corner_threshold
            left, right = x < t, x > self.screen_width - t
            top, bottom = y < t, y > self.screen_height - t
            return (left or right) and (top or bottom)
        except Exception as e:
            print(f"Failsafe check error: {e}")
            return False

    def get_cursor_position(self):
        try:
            return pyautogui.position()
        except Exception:
            return (0, 0)

    def failsafe_cleanup(self):
        if self.is_dragging:
            self.end_drag()
        for button in ('left', 'right', 'middle'):
            try:
                pyautogui.mouseUp(button=button, _pause=False)
            except Exception:
                pass
        mods = ('ctrl', 'shift', 'alt', 'win') if IS_WIN else ('ctrl', 'shift', 'alt', 'command')
        for key in mods:
            try:
                pyautogui.keyUp(key, _pause=False)
            except Exception:
                pass
        self.cleanup_laser()

    # ------------------------------------------------------------ secure file transfer

    def initiate_secure_transfer(self):
        print("\n--- Starting Secure Transfer Sequence ---")
        file_path = self.get_file_path_at_cursor()
        if not file_path:
            print("❌ Transfer Aborted: No file selected.")
            return None

        max_mb = config.max_send_mb
        file_size_mb = os.path.getsize(file_path) / (1024 * 1024)
        if file_size_mb > max_mb:
            msg = f"File is too large!\n\nSelected: {file_size_mb:.2f} MB\nLimit: {max_mb} MB"
            print(f"❌ {msg}")
            show_alert_popup("Transfer Blocked", msg)
            return None

        if file_path.lower().endswith(FORBIDDEN_EXTS):
            print(f"❌ Security Risk: Executable files ({file_path}) are not allowed.")
            return None

        print(f"🛡️ Scanning {os.path.basename(file_path)} for malware...")
        if self.scan_file(file_path):
            print("✅ File is Safe. Ready for Network Transfer.")
            return file_path
        print("⛔ DANGER: Malware detected or Scan Failed! Transfer blocked.")
        return None

    def scan_file(self, filepath):
        if IS_WIN:
            return self.scan_file_windows_defender(filepath)
        scanner = shutil.which("clamscan")
        if not scanner:
            show_alert_popup(
                "Security Error",
                "ClamAV (clamscan) not found.\n\nInstall it (brew install clamav, then run freshclam once).\n"
                "File transfer blocked for security.",
            )
            return False
        try:
            r = subprocess.run([scanner, "--no-summary", filepath],
                               capture_output=True, text=True, timeout=90)
        except subprocess.TimeoutExpired:
            show_alert_popup("Timeout", "Virus scan took too long.")
            return False
        except Exception as e:
            show_alert_popup("System Error", f"An error occurred during scan:\n{e}")
            return False
        if r.returncode == 0:
            return True
        if r.returncode == 1:
            show_alert_popup("CRITICAL SECURITY ALERT", f"Malware Detected in file:\n{os.path.basename(filepath)}")
        else:
            show_alert_popup("Scan Error", f"ClamAV failed.\nError Code: {r.returncode}")
        return False

    def scan_file_windows_defender(self, filepath):
        defender_path = r"C:\Program Files\Windows Defender\MpCmdRun.exe"
        if not os.path.exists(defender_path):
            show_alert_popup(
                "Security Error",
                "Windows Defender is not installed or cannot be found.\n\nFile transfer blocked for security.",
            )
            return False

        cmd = [defender_path, "-Scan", "-ScanType", "3", "-File", filepath]
        try:
            startupinfo = subprocess.STARTUPINFO()
            startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            process = subprocess.run(cmd, capture_output=True, text=True, startupinfo=startupinfo, timeout=15)
            output = process.stdout if process.stdout else ""
            if process.returncode == 0:
                return True
            elif process.returncode == 2:
                if "0x800106BA" in output or "0x800106ba" in output:
                    show_alert_popup(
                        "Security Alert: Defender is OFF",
                        "File Transfer Blocked!\n\nWindows Defender Service is turned OFF or Disabled.",
                    )
                else:
                    show_alert_popup("CRITICAL SECURITY ALERT", f"Malware Detected in file:\n{os.path.basename(filepath)}")
                return False
            else:
                show_alert_popup("Scan Error", f"Windows Defender failed to scan the file.\nError Code: {process.returncode}")
                return False
        except subprocess.TimeoutExpired:
            show_alert_popup("Timeout", "Virus scan took too long.")
            return False
        except Exception as e:
            show_alert_popup("System Error", f"An error occurred during scan:\n{e}")
            return False

    def get_file_path_at_cursor(self):
        if IS_MAC:
            return self._finder_selection_mac()
        if IS_WIN:
            return self._explorer_selection_windows()
        return None

    def _finder_selection_mac(self):
        script = '''
        tell application "Finder"
            set sel to selection as alias list
            if (count of sel) > 0 then return POSIX path of (item 1 of sel)
        end tell
        return ""
        '''
        try:
            r = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=5)
            path = r.stdout.strip()
            return path if path and os.path.isfile(path) else None
        except Exception as e:
            print(f"Finder selection error: {e}")
            return None

    def _explorer_selection_windows(self):
        try:
            foreground_hwnd = win32gui.GetForegroundWindow()
            if foreground_hwnd == 0:
                return None
            shell = win32com.client.Dispatch("Shell.Application")
            for window in shell.Windows():
                if window.HWND == foreground_hwnd:
                    selected_items = window.Document.SelectedItems()
                    if selected_items.Count > 0:
                        file_path = selected_items.Item(0).Path
                        if os.path.exists(file_path):
                            return file_path
                    return None
        except Exception as e:
            print(f"⚠️ An error occurred during win32com file grab: {e}")

        # Keyboard fallback logic
        pyperclip.copy('')
        try:
            pyautogui.click(_pause=False)
            time.sleep(0.15)
            pyautogui.hotkey('ctrl', 'shift', 'c', _pause=False)
            time.sleep(0.3)
            path = pyperclip.paste()
            if not path:
                pyautogui.keyDown('shift')
                time.sleep(0.05)
                pyautogui.rightClick(_pause=False)
                pyautogui.keyUp('shift')
                time.sleep(0.5)
                pyautogui.press('a')
                time.sleep(0.3)
                path = pyperclip.paste()
                pyautogui.press('esc')
                time.sleep(0.1)
            if path:
                cleaned = path.strip().strip('"').strip("'")
                if os.path.exists(cleaned):
                    return cleaned
        except Exception as e:
            print(f"❌ Keyboard method error: {e}")
            pyautogui.press('esc')
        return None

    # ------------------------------------------------------------ action dispatch

    def execute(self, gesture: str, action: str):
        snapshot = self.ctx.get_snapshot() if self.ctx else None
        actions = {
            "LEFT_CLICK":    self.left_click,
            "RIGHT_CLICK":   self.right_click,
            "DOUBLE_CLICK":  self.double_left_click,
            "SCROLL_UP":     lambda: self.scroll(3),
            "SCROLL_DOWN":   lambda: self.scroll(-3),
            "NEXT_SLIDE":    self.right_slide,
            "PREV_SLIDE":    self.left_slide,
            "START_SLIDE":   self.start_slide,
            "CLOSE_SLIDE":   self.close_slide,
            "COLLAPSE":      self.colaps,
            "START_DRAG":    self.start_drag,
            "END_DRAG":      self.end_drag,
            "COPY":          self.copy,
            "PASTE":         self.paste,
            "NEXT_TAB":      self.next_tab,
            "PREV_TAB":      self.prev_tab,
            "NEXT_WINDOW":   self.next_window,
            "PREV_WINDOW":   self.prev_window,
        }
        fn = actions.get(action)
        if fn:
            fn()
            if self.ctx and snapshot is not None:
                self.ctx.log_event(raw_gesture=gesture, snapshot=snapshot, action_taken=action)
        else:
            print(f"[execute] Unknown action: {action}")