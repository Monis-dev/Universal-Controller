import tkinter as tk

import platform_compat as pc


class ScreenDrawer:
    def __init__(self, master, screen_width, screen_height):
        self.root = tk.Toplevel(master)

        self.transparent_color = "lime green"
        bg = pc.overlay_bg(self.transparent_color)

        self.root.overrideredirect(True)
        self.root.wm_attributes('-topmost', True)
        self.root.configure(bg=bg)
        self.root.geometry(f"{screen_width}x{screen_height}+0+0")

        self.canvas = tk.Canvas(
            self.root,
            width=screen_width,
            height=screen_height,
            bg=bg,
            highlightthickness=0,
        )
        self.canvas.pack()
        self.root.update()
        self.make_unfocusable()
        self.root.withdraw()

    def make_unfocusable(self):
        # toolwindow=False keeps the exact Windows styles this overlay already used
        pc.make_overlay(self.root, self.transparent_color, toolwindow=False)

    def show(self):
        self.root.deiconify()
        self.root.update()
        self.make_unfocusable()

    def hide(self):
        self.root.withdraw()

    def draw_keyboard(self, layout, key_bg_color="#1e293b", key_text_color="#f8fafc"):
        self.enter_rect_id = None
        for key_data in layout:
            x, y = key_data['x'], key_data['y']
            w, h = key_data['width'], key_data['height']
            char = key_data['char']
            is_action = key_data.get('kind') == 'action'
            fill_col = "#2563eb" if is_action else key_bg_color
            font_sz = 14 if is_action else 20
            rect_id = self.canvas.create_rectangle(
                x, y, x + w, y + h,
                fill=fill_col,
                outline="#475569",
                width=2,
            )
            if char == "ENTER":
                self.enter_rect_id = rect_id
            self.canvas.create_text(
                x + w / 2, y + h / 2,
                text="ENTER ↵" if char == "ENTER" else char,
                fill=key_text_color,
                font=(pc.UI_FONT, font_sz, "bold"),
            )

    def highlight_enter(self, active: bool):
        if getattr(self, "enter_rect_id", None) is not None:
            self.canvas.itemconfig(
                self.enter_rect_id,
                fill="#16a34a" if active else "#2563eb",
            )

    def draw_path_point(self, x, y, radius=5, color='red'):
        self.canvas.create_oval(
            x - radius, y - radius, x + radius, y + radius,
            fill=color, outline='', tags='swipe_path'
        )

    def clear_swipe_path(self):
        self.canvas.delete('swipe_path')