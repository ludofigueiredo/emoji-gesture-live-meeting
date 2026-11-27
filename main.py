"""Geste -> emoji sur webcam, exposé via une caméra virtuelle (OBS) pour Google Meet.

Gestes : pouce levé -> 👍 ; main ouverte -> ✋ ; V -> ✌️
Aperçu local (--preview) : touche q pour quitter. Sinon Ctrl+C.
"""
import argparse
import os
import sys
import time

import cv2
import numpy as np
import mediapipe as mp
from mediapipe.tasks.python import BaseOptions, vision

HERE = os.path.dirname(os.path.abspath(__file__))
MODEL = os.path.join(HERE, "models", "hand_landmarker.task")
EMOJI_DIR = os.path.join(HERE, "emojis")

EMOJIS = {"thumbs_up": "👍", "open_palm": "✋", "victory": "✌️"}


# ---------- Emojis ----------
def build_emoji_png(char, path, size=256):
    """Rend un emoji couleur en PNG transparent via Pillow + Segoe UI Emoji."""
    from PIL import Image, ImageDraw, ImageFont

    font = ImageFont.truetype("C:/Windows/Fonts/seguiemj.ttf", 109)  # taille bitmap native
    img = Image.new("RGBA", (160, 160), (0, 0, 0, 0))
    ImageDraw.Draw(img).text((80, 80), char, font=font, embedded_color=True, anchor="mm")
    img = img.resize((size, size), Image.LANCZOS)
    img.save(path)


def load_emojis():
    os.makedirs(EMOJI_DIR, exist_ok=True)
    out = {}
    for name, char in EMOJIS.items():
        path = os.path.join(EMOJI_DIR, f"{name}.png")
        if not os.path.exists(path):
            build_emoji_png(char, path)
        out[name] = cv2.imread(path, cv2.IMREAD_UNCHANGED)
    return out


def overlay(frame, img, x, y, size):
    img = cv2.resize(img, (size, size), interpolation=cv2.INTER_AREA)
    h, w = frame.shape[:2]
    x, y = max(0, min(x, w - size)), max(0, min(y, h - size))
    alpha = img[:, :, 3:4].astype(np.float32) / 255.0
    roi = frame[y:y + size, x:x + size].astype(np.float32)
    frame[y:y + size, x:x + size] = (alpha * img[:, :, :3] + (1 - alpha) * roi).astype(np.uint8)


# ---------- Reconnaissance des gestes ----------
def _d(a, b):
    return float(np.hypot(a.x - b.x, a.y - b.y))


def finger_states(lm):
    """Pour index/majeur/annulaire/auriculaire : True si le doigt est tendu.
    Tendu = le bout est plus loin du poignet que l'articulation PIP (indépendant de l'orientation)."""
    wrist = lm[0]
    return [_d(lm[tip], wrist) > _d(lm[pip], wrist) * 1.1
            for tip, pip in ((8, 6), (12, 10), (16, 14), (20, 18))]


def classify(lm):
    ext = finger_states(lm)
    hand_size = _d(lm[0], lm[9]) or 1e-6  # poignet -> base du majeur
    # Pouce tendu : bout loin de la base de l'index
    thumb_ext = _d(lm[4], lm[5]) > hand_size * 0.9
    # Pouce vers le haut : bout nettement au-dessus de l'articulation IP et du poignet (y image inversé)
    thumb_up = lm[4].y < lm[3].y < lm[2].y and lm[4].y < lm[0].y - hand_size * 0.6

    if thumb_up and not any(ext):
        return "thumbs_up"
    if all(ext) and thumb_ext:
        return "open_palm"
    if ext[0] and ext[1] and not ext[2] and not ext[3]:
        return "victory"
    return None


class Debouncer:
    """Active un geste après N images stables, le garde HOLD secondes après la dernière détection."""

    def __init__(self, stable_frames=5, hold=1.5):
        self.stable_frames, self.hold = stable_frames, hold
        self.candidate, self.count = None, 0
        self.active, self.last_seen = None, 0.0

    def update(self, gesture):
        now = time.time()
        if gesture and gesture == self.candidate:
            self.count += 1
        else:
            self.candidate, self.count = gesture, 1 if gesture else 0
        if gesture and self.count >= self.stable_frames:
            self.active, self.last_seen = gesture, now
        elif self.active and now - self.last_seen > self.hold:
            self.active = None
        return self.active


# ---------- Principal ----------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--camera", type=int, default=0, help="index de la webcam")
    ap.add_argument("--width", type=int, default=1280)
    ap.add_argument("--height", type=int, default=720)
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--stable", type=int, default=5, help="images stables avant affichage")
    ap.add_argument("--hold", type=float, default=1.5, help="secondes d'affichage après le geste")
    ap.add_argument("--size", type=int, default=200, help="taille de l'emoji en pixels")
    ap.add_argument("--preview", action="store_true", help="fenêtre d'aperçu locale")
    ap.add_argument("--no-vcam", action="store_true", help="test sans caméra virtuelle (aperçu seul)")
    args = ap.parse_args()

    emojis = load_emojis()
    detector = vision.HandLandmarker.create_from_options(vision.HandLandmarkerOptions(
        base_options=BaseOptions(model_asset_path=MODEL),
        running_mode=vision.RunningMode.VIDEO,
        num_hands=1,
        min_hand_detection_confidence=0.6,
        min_tracking_confidence=0.5,
    ))

    cap = cv2.VideoCapture(args.camera, cv2.CAP_DSHOW)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, args.width)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, args.height)
    if not cap.isOpened():
        sys.exit("Webcam introuvable (essaie --camera 1).")
    w, h = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))

    cam = None
    if not args.no_vcam:
        import pyvirtualcam
        try:
            cam = pyvirtualcam.Camera(width=w, height=h, fps=args.fps, fmt=pyvirtualcam.PixelFormat.BGR)
        except Exception as e:
            sys.exit(f"Caméra virtuelle indisponible : {e}\n"
                     "-> Installe OBS Studio, lance-le une fois, puis clique « Démarrer la caméra virtuelle »,"
                     " puis ferme OBS (ou garde-le ouvert) et relance ce script.")
        print(f"Caméra virtuelle : {cam.device} ({w}x{h}@{args.fps}). Choisis-la dans Meet.")

    deb = Debouncer(args.stable, args.hold)
    show_preview = args.preview or args.no_vcam
    t0 = time.time()
    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            res = detector.detect_for_video(
                mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb), int((time.time() - t0) * 1000))

            gesture = classify(res.hand_landmarks[0]) if res.hand_landmarks else None
            active = deb.update(gesture)

            if active:
                overlay(frame, emojis[active], 30, 30, args.size)

            if cam:
                cam.send(frame)
                cam.sleep_until_next_frame()
            if show_preview:
                dbg = frame.copy()
                cv2.putText(dbg, f"geste: {gesture} | actif: {active}", (10, h - 15),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)
                cv2.imshow("preview (q pour quitter)", dbg)
                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break
    except KeyboardInterrupt:
        pass
    finally:
        cap.release()
        if cam:
            cam.close()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
