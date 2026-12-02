import tkinter as tk
import threading
import feedback_overlay

class StatusAnimation:
    def __init__(self, root, message="", width=300, height=300):
        self.root = root
        self.width = width
        self.height = height
        
        # 1. CENTER THE WINDOW
        ws = root.winfo_screenwidth()
        hs = root.winfo_screenheight()
        x = (ws/2) - (width/2)
        y = (hs/2) - (height/2)
        root.geometry('%dx%d+%d+%d' % (width, height, x, y))
        
        # 2. REMOVE BORDERS & KEEP ON TOP
        root.overrideredirect(True)
        root.attributes('-topmost', True)
        
        # 3. SET TRANSPARENCY (The Magic Part)
        # We choose a color that is unlikely to be used in the design
        self.transparent_bg = '#add123'  
        
        # Set window background to this color
        root.config(bg=self.transparent_bg)
        
        # Tell Windows to make this specific color invisible
        # Note: This works on Windows. On Mac/Linux, this attribute differs.
        try:
            root.attributes('-transparentcolor', self.transparent_bg)
        except Exception:
            # Fallback for non-Windows: just make it semi-transparent
            root.attributes('-alpha', 0.8)

        # 4. SETUP CANVAS
        # The canvas background must MATCH the window background to be invisible
        self.cx = width / 2
        self.cy = height / 2 - 20 
        self.radius = 70
        
        self.canvas = tk.Canvas(root, width=width, height=height, 
                                bg=self.transparent_bg, # Match transparent color
                                highlightthickness=0)   # Remove canvas border
        self.canvas.pack()
        
        # 5. DRAW TEXT ON CANVAS
        # Instead of a Label widget (which might have jagged edges), 
        # we draw text directly on the canvas for better transparency handling.
        self.canvas.create_text(self.cx, self.cy + self.radius + 30, 
                                text=message, 
                                fill="white", # Text Color
                                font=("Segoe UI", 16, "bold"),
                                tags="text_shadow")
                                
        # Animation state
        self.angle = 0
        self.animation_speed = 10 
        self.step_size = 15 
        self.current_color = ""

    def start_success(self):
        self.current_color = "#00FF00" # Bright Green
        self._animate_circle(on_complete=self._animate_checkmark)

    def start_failure(self):
        self.current_color = "#FF0000" # Bright Red
        self._animate_circle(on_complete=self._animate_cross)

    def _animate_circle(self, on_complete):
        if self.angle <= 360:
            self.canvas.delete("circle")
            self.canvas.create_arc(
                self.cx - self.radius, self.cy - self.radius,
                self.cx + self.radius, self.cy + self.radius,
                start=90, extent=-self.angle,
                style=tk.ARC, outline=self.current_color, width=8, tags="circle"
            )
            self.angle += self.step_size
            self.root.after(self.animation_speed, lambda: self._animate_circle(on_complete))
        else:
            on_complete()

    def _animate_checkmark(self):
        # Coordinates relative to center
        p1 = (self.cx - 25, self.cy + 5)
        p2 = (self.cx - 5, self.cy + 25)
        p3 = (self.cx + 35, self.cy - 20)
        self._draw_line_animated(p1, p2, lambda: self._draw_line_animated(p2, p3))

    def _animate_cross(self):
        offset = 25
        p1 = (self.cx - offset, self.cy - offset)
        p2 = (self.cx + offset, self.cy + offset)
        p3 = (self.cx + offset, self.cy - offset)
        p4 = (self.cx - offset, self.cy + offset)
        self._draw_line_animated(p1, p2, lambda: self._draw_line_animated(p3, p4))

    def _draw_line_animated(self, start, end, callback=None, progress=0):
        x1, y1 = start
        x2, y2 = end
        cx = x1 + (x2 - x1) * progress
        cy = y1 + (y2 - y1) * progress
        
        self.canvas.create_line(x1, y1, cx, cy, fill=self.current_color, width=8, capstyle=tk.ROUND, tags="symbol")
        
        if progress < 1:
            self.root.after(10, lambda: self._draw_line_animated(start, end, callback, progress + 0.15))
        elif callback:
            callback()

def _run_ui(is_success, message):
    try:
        root = tk.Tk()
        anim = StatusAnimation(root, message=message)
        if is_success:
            anim.start_success()
        else:
            anim.start_failure()
        
        # Close automatically after 2.5 seconds
        root.after(2500, root.destroy)
        root.mainloop()
    except Exception as e:
        print(f"UI Error: {e}")


def show_success(message="Success"):
    clean = str(message or "Success").replace("\n", " ").strip()
    feedback_overlay.show_action(clean, "ok")


def show_failure(message="Failed"):
    clean = str(message or "Failed").replace("\n", " ").strip()
    feedback_overlay.show_action(clean, "error")

if __name__ == "__main__":
    print("Testing Success...")
    show_success("Transfer Complete")
    import time
    time.sleep(3)
    print("Testing Failure...")
    show_failure("Connection Lost")