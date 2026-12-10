"""Single shared camera. Fixes the 'refresh error':
   * the camera is opened ONCE by one background thread (not once per page load)
   * browser refresh only closes the HTTP stream - the camera keeps running
   * start/stop is protected by a lock, so toggling can't open it twice
"""
import threading, time, os
import cv2, numpy as np
from ai_detection import FaceDetector, anonymize


class Camera:
    def __init__(self, index=0):
        self.index = index
        self.lock = threading.Lock()
        self.detector = FaceDetector()
        self.cap = None
        self.running = False
        self.thread = None
        self.count = 0
        self.has_feed = False                       # True only while real frames arrive
        self.error = ""
        self._jpeg = self._placeholder("Camera Off")

    # ---------- control ----------
    def start(self):
        with self.lock:
            if self.running:
                return
            try:
                self.cap = cv2.VideoCapture(self.index, cv2.CAP_DSHOW) if os.name == "nt" else cv2.VideoCapture(self.index)
            except Exception as exc:
                self.cap = None
                self.running = False
                self.has_feed = False
                self.error = f"Unable to open camera: {exc}"
                self._jpeg = self._placeholder("Camera unavailable")
                return
            if self.cap is None or not self.cap.isOpened():
                self.error = "Camera unavailable. Check that a webcam is connected and not in use by another app."
                self.cap.release()
                self.cap = None
                self.running = False
                self.has_feed = False
                self._jpeg = self._placeholder("Camera unavailable")
                return
            self.error = ""
            self.running = True
            self.thread = threading.Thread(target=self._loop, daemon=True)
            self.thread.start()

    def stop(self):
        with self.lock:
            self.running = False
        if self.thread:
            self.thread.join(timeout=3)
        with self.lock:
            if self.cap:
                self.cap.release()
                self.cap = None
            self.count = 0
            self.has_feed = False
            self.error = ""
            self._jpeg = self._placeholder("Camera Off")      # last frame is discarded

    def is_on(self):
        return self.running

    # ---------- worker ----------
    def _loop(self):
        last_detect, boxes = 0, []
        while self.running:
            if not self.cap or not self.cap.isOpened():
                self.has_feed = False
                self._jpeg = self._placeholder("No camera found")
                time.sleep(1)
                continue
            ok, frame = self.cap.read()
            if not ok:
                time.sleep(0.1)
                continue
            self.has_feed = True
            if time.time() - last_detect > 0.5:               # detect ~2x per second
                try:
                    boxes = self.detector.detect(frame)
                    self.count = len(boxes)
                except Exception as exc:
                    self.error = f"Face detection error: {exc}"
                    boxes = []
                    self.count = 0
                last_detect = time.time()
            frame = anonymize(frame, boxes)                   # faces blurred BEFORE encoding
            ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 75])
            if ok:
                self._jpeg = buf.tobytes()
            time.sleep(0.03)

    # ---------- output ----------
    @staticmethod
    def _placeholder(text):
        img = np.full((360, 640, 3), 25, np.uint8)
        cv2.putText(img, text, (170, 190), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (200, 200, 200), 2)
        return cv2.imencode(".jpg", img)[1].tobytes()

    def frames(self):
        """MJPEG generator. Ends quietly when the browser refreshes/closes."""
        try:
            while True:
                yield (b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + self._jpeg + b"\r\n")
                time.sleep(0.06)
        except GeneratorExit:
            return


camera = Camera()
