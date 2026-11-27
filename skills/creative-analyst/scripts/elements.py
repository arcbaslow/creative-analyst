# /// script
# requires-python = ">=3.10"
# dependencies = ["easyocr", "opencv-python-headless<5", "numpy"]
# ///
import json
import re
import sys
from pathlib import Path

import cv2
import easyocr
import numpy as np

# EasyOCR's Russian model has no Kazakh letters, so Kazakh copy is read without them and is not matched here.
CTA = re.compile(
    r"\b(оформ|откр|получ|узна|подроб|подат|заявк|купи|скача|установ|регистр|запиш|перейд|звони)"
    r"|\b(apply|get|download|install|sign up|learn more|shop|buy|order|book)\b",
    re.IGNORECASE,
)
OFFER = re.compile(r"\d|%|₸|\$|млн|тыс|тенге", re.IGNORECASE)
LEGAL = re.compile(r"лиценз|license|АРРФР|КНРДА", re.IGNORECASE)
# Text under 1.5% of the image height is UI inside product mock-ups or fine print, not copy a viewer reads.
MIN_TEXT_HEIGHT = 0.015


def main() -> None:
    if len(sys.argv) < 2:
        sys.exit("usage: elements.py <image> [image ...]")
    reader = easyocr.Reader(["ru", "en"], gpu=False, verbose=False)
    faces = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    out = []
    for src in map(Path, sys.argv[1:]):
        img = cv2.imdecode(np.fromfile(src, dtype=np.uint8), cv2.IMREAD_COLOR)
        h, w = img.shape[:2]
        elements = []
        for quad, text, conf in reader.readtext(img):
            if conf < 0.3:
                continue
            xs, ys = [p[0] for p in quad], [p[1] for p in quad]
            box = [int(min(xs)), int(min(ys)), int(max(xs)), int(max(ys))]
            if LEGAL.search(text):
                kind = "legal"
            elif box[3] - box[1] < MIN_TEXT_HEIGHT * h:
                continue
            else:
                kind = "cta" if CTA.search(text) else "offer" if OFFER.search(text) else "text"
            elements.append({"kind": kind, "box": box, "text": text})
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        side = min(h, w)
        for x, y, fw, fh in faces.detectMultiScale(gray, 1.1, 6, minSize=(side // 12, side // 12)):
            elements.append({"kind": "face", "box": [int(x), int(y), int(x + fw), int(y + fh)]})
        out.append({"image": str(src), "size": [w, h], "elements": elements})
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
