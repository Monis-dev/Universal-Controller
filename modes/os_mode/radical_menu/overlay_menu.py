import tkinter as tk
import math
import ctypes
from typing import Callable, List, Optional
import win32api
import win32con
import win32gui

class RadialMenuItem:
    def __init__(
        self,
        text: str,
        command: Optional[Callable] = None,
        icon: str = "",
        bg_color: str = "#1e293b",
        hover_color: str = "#2563eb",
        text_color: str = "#f8fafc"
    ):
        self.text = text
        self.command = command
        self.icon = icon
        self.bg_color = bg_color
        self.hover_color = hover_color
        self.text_color = text_color


class RadialMenuOverlay:
    def __init__(self, root: tk.Tk):
        self.root = root

        # Auto-detect Windows DPI scale factor (1.0 = 100%, 1.5 = 150%, etc.)
        self.scale_factor = self._get_dpi_scale()

        # Dynamically scaled radii
        self.r_inner = int(60 * self.scale_factor)
        self.r_outer = int(180 * self.scale_factor)
        self.size = int((self.r_outer + 35) * 2)
        self.center = self.size // 2

        self.window = tk.Toplevel(self.root)
        self.window.withdraw()
        self.window.overrideredirect(True)
        self.window.attributes("-topmost", True)

        self.transparent_color = "#000001"
        self.window.configure(bg=self.transparent_color)
        self.window.wm_attributes("-transparentcolor", self.transparent_color)

        self.canvas = tk.Canvas(
            self.window,
            width=self.size,
            height=self.size,
            bg=self.transparent_color,
            highlightthickness=0
        )
        self.canvas.pack(fill=tk.BOTH, expand=True)

        self.items: List[RadialMenuItem] = []
        self.is_visible: bool = False
        self.active_index: Optional[int] = None
        self.target_hwnd: Optional[int] = None

        self.pending_index: Optional[int] = None
        self.pending_count: int = 0
        self.CONFIRM_FRAMES = 2
        self.HIT_MARGIN = 10
        self.window.update_idletasks()
        self._make_unfocusable()

    def _make_unfocusable(self):
        try:
            hwnd = self.window.winfo_id()
            styles = win32gui.GetWindowLong(hwnd, win32con.GWL_EXSTYLE)
            win32gui.SetWindowLong(
                hwnd,
                win32con.GWL_EXSTYLE,
                styles
                | win32con.WS_EX_LAYERED
                | win32con.WS_EX_TRANSPARENT
                | win32con.WS_EX_NOACTIVATE
                | win32con.WS_EX_TOOLWINDOW,
            )
            r, g, b = self.window.winfo_rgb(self.transparent_color)
            colorkey = win32api.RGB(r // 256, g // 256, b // 256)
            win32gui.SetLayeredWindowAttributes(hwnd, colorkey, 0, win32con.LWA_COLORKEY)
        except Exception as e:
            print(f"[RadialMenu] layered style error: {e}")

    def _get_dpi_scale(self) -> float:
        """Dynamically gets monitor scaling factor on Windows."""
        try:
            hdc = ctypes.windll.user32.GetDC(0)
            dpi = ctypes.windll.gdi32.GetDeviceCaps(hdc, 88) # LOGPIXELSX
            ctypes.windll.user32.ReleaseDC(0, hdc)
            return dpi / 96.0
        except Exception:
            return 1.0

    def show(self, screen_x: int, screen_y: int, items: List[RadialMenuItem]):
        self.items = items
        self.active_index = None
        self.is_visible = True

        offset = int(self.r_inner * 0.8)
        spawn_x = screen_x + offset
        spawn_y = screen_y + offset

        win_x = int(spawn_x - self.center)
        win_y = int(spawn_y - self.center)

        screen_w = self.root.winfo_screenwidth()
        screen_h = self.root.winfo_screenheight()
        win_x = max(0, min(win_x, screen_w - self.size))
        win_y = max(0, min(win_y, screen_h - self.size))

        try:
            self.target_hwnd = win32gui.GetForegroundWindow()
        except Exception:
            self.target_hwnd = None

        self.window.geometry(f"{self.size}x{self.size}+{win_x}+{win_y}")
        self.window.deiconify()
        self.window.lift()
        self.window.update_idletasks()
        self._make_unfocusable()

        actual_x = self.window.winfo_rootx()
        actual_y = self.window.winfo_rooty()
        print(f"[SHOW] click=({screen_x},{screen_y}) requested_topleft=({win_x},{win_y}) "
              f"actual_topleft=({actual_x},{actual_y}) size={self.size} center={self.center} "
              f"scale={self.scale_factor}")

        self._build_static_canvas()
    def hide(self):
        self.is_visible = False
        self.active_index = None
        self.canvas.delete("all")
        self.window.withdraw()

    def _build_static_canvas(self):
        """Draws all arcs and text once with persistent tags."""
        self.canvas.delete("all")
        if not self.items:
            return

        cx, cy = self.center, self.center
        span = 360.0 / len(self.items)

        for i, item in enumerate(self.items):
            tk_start_angle = 90.0 - (i * span)

            # Arc Slice Tag: arc_0, arc_1, etc.
            self.canvas.create_arc(
                cx - self.r_outer, cy - self.r_outer,
                cx + self.r_outer, cy + self.r_outer,
                start=tk_start_angle, extent=-span,
                fill=item.bg_color,
                outline="#475569",
                width=1,
                tags=f"arc_{i}"
            )

            # Text
            mid_angle_deg = 90.0 - (i * span) - (span / 2.0)
            mid_rad = math.radians(mid_angle_deg)
            mid_r = (self.r_inner + self.r_outer) / 2.0

            tx = cx + mid_r * math.cos(mid_rad)
            ty = cy - mid_r * math.sin(mid_rad)

            display_text = f"{item.icon} {item.text}".strip()
            self.canvas.create_text(
                tx, ty, text=display_text,
                fill=item.text_color,
                font=("Segoe UI", int(10 * self.scale_factor), "bold"),
                tags=f"txt_{i}"
            )

        # Center Hub
        self.canvas.create_oval(
            cx - self.r_inner, cy - self.r_inner,
            cx + self.r_inner, cy + self.r_inner,
            fill="#0f172a", outline="#64748b", width=2
        )
        self.canvas.create_text(
            cx, cy, text="✕", fill="#94a3b8",
            font=("Segoe UI", int(13 * self.scale_factor), "bold")
        )

    def update_cursor_position(self, current_screen_x: int = 0, current_screen_y: int = 0):
        if not self.is_visible or not self.items:
            return

        win_root_x = self.window.winfo_rootx()
        win_root_y = self.window.winfo_rooty()
        dx = current_screen_x - (win_root_x + self.center)
        dy = current_screen_y - (win_root_y + self.center)

        dist = math.hypot(dx, dy)
        span = 360.0 / len(self.items)

        cancel_radius = self.r_outer * 3  # generous cap — cancel by moving well clear of the menu
        dead_zone = (self.r_inner - self.HIT_MARGIN) if self.active_index is not None else self.r_inner
        in_ring = dead_zone <= dist <= cancel_radius

        raw_active = None
        if in_ring:
            angle = math.degrees(math.atan2(dx, -dy)) % 360
            raw_active = int(angle // span)

        if raw_active == self.pending_index:
            self.pending_count += 1
        else:
            self.pending_index = raw_active
            self.pending_count = 1
        if self.pending_count < self.CONFIRM_FRAMES or raw_active == self.active_index:
            return
        new_active = raw_active
        if self.active_index is not None and self.active_index < len(self.items):
            old_item = self.items[self.active_index]
            self.canvas.itemconfig(f"arc_{self.active_index}", fill=old_item.bg_color, outline="#475569", width=1)
        if new_active is not None and new_active < len(self.items):
            new_item = self.items[new_active]
            self.canvas.itemconfig(f"arc_{new_active}", fill=new_item.hover_color, outline="#38bdf8", width=3)
        self.active_index = new_active

    def trigger_selection(self):
        if not self.is_visible:
            return
        selected_item = None
        if self.active_index is not None and 0 <= self.active_index < len(self.items):
            selected_item = self.items[self.active_index]
        target = self.target_hwnd
        self.hide()
        self.window.update_idletasks()
        if selected_item is not None:
            print(f"[RadialMenu] Selected: {selected_item.text}")
            if target:
                try:
                    if win32gui.GetForegroundWindow() != target:
                        win32gui.SetForegroundWindow(target)
                except Exception:
                    pass
            if selected_item.command:
                selected_item.command()