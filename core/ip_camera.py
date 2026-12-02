import cv2
import threading
import time

class LatestFrameCamera:
    def __init__(self, url):
        self.cap = cv2.VideoCapture(url)
        self.frame = None
        self.lock = threading.Lock()
        self.running = True
        if self.cap.isOpened():
            threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        while self.running:
            ok, f = self.cap.read()
            if not ok:
                time.sleep(0.01)
                continue
            with self.lock:
                self.frame = f

    def isOpened(self):
        return self.cap.isOpened()

    def set(self, *args):
        return self.cap.set(*args)

    def read(self):
        with self.lock:
            f, self.frame = self.frame, None  # hand out each frame once
        return (f is not None), f

    def release(self):
        self.running = False
        time.sleep(0.05)
        self.cap.release()