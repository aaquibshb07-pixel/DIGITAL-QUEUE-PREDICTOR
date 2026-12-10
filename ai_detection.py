"""Local face detection for live queue occupancy; face regions are blurred before streaming."""
import cv2

class FaceDetector:
    def __init__(self):
        cascade_path = cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
        self.cascade = cv2.CascadeClassifier(cascade_path)
        if self.cascade.empty():
            raise RuntimeError("OpenCV frontal-face cascade could not be loaded")

    def detect(self, frame):
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        gray = cv2.equalizeHist(gray)
        faces = self.cascade.detectMultiScale(
            gray, scaleFactor=1.1, minNeighbors=5, minSize=(35, 35)
        )
        return [(int(x), int(y), int(x+w), int(y+h)) for x,y,w,h in faces]

def anonymize(frame, boxes):
    h, w = frame.shape[:2]
    for x1,y1,x2,y2 in boxes:
        x1,y1,x2,y2=max(0,x1),max(0,y1),min(w,x2),min(h,y2)
        roi=frame[y1:y2,x1:x2]
        if roi.size:
            small=cv2.resize(roi,(max(1,roi.shape[1]//12),max(1,roi.shape[0]//12)))
            frame[y1:y2,x1:x2]=cv2.resize(small,(roi.shape[1],roi.shape[0]),interpolation=cv2.INTER_NEAREST)
            cv2.rectangle(frame,(x1,y1),(x2,y2),(60,220,60),2)
    return frame
