"""Geste -> emoji sur webcam, exposé via une caméra virtuelle (OBS) pour Google Meet.

Mode follow (défaut) : un pouce levé 3D remplace ta main, la suit et tourne comme elle.
Mode gesture : pouce levé -> 👍 ; main ouverte -> ✋ ; V -> ✌️
Aperçu local (--preview) : touche q pour quitter. Sinon Ctrl+C.
"""
import argparse
import os
import sys
import threading
import time

import cv2
import numpy as np
import mediapipe as mp
from mediapipe.tasks.python import BaseOptions, vision

from render3d import Renderer3D, RotationSmoother, hand_rotation, load_mesh, roll_only

HERE = os.path.dirname(os.path.abspath(__file__))
MODEL = os.path.join(HERE, "models", "hand_landmarker.task")
EMOJI_DIR = os.path.join(HERE, "assets", "emojis")

EMOJIS = ("thumbs_up", "open_palm", "victory", "heart")
DEFAULT_MODEL = os.path.join(HERE, "assets", "emojis", "dino.glb")
DEFAULT_W_IMAGE = os.path.join(HERE, "assets", "wesype_logo.jpg")


# ---------- Emojis ----------
def load_emojis():
    """Charge les emojis 3D (Microsoft Fluent Emoji, licence MIT) depuis assets/emojis/."""
    out = {}
    for name in EMOJIS:
        path = os.path.join(EMOJI_DIR, f"{name}.png")
        img = cv2.imread(path, cv2.IMREAD_UNCHANGED)
        if img is None:
            sys.exit(f"Emoji introuvable : {path}")
        out[name] = img
    return out


def overlay(frame, img, x, y, size):
    """Colle img (RGBA) carré de côté `size` avec son coin haut-gauche en (x, y), découpé aux bords."""
    img = cv2.resize(img, (size, size), interpolation=cv2.INTER_AREA)
    h, w = frame.shape[:2]
    x0, y0, x1, y1 = max(x, 0), max(y, 0), min(x + size, w), min(y + size, h)
    if x1 <= x0 or y1 <= y0:
        return
    img = img[y0 - y:y1 - y, x0 - x:x1 - x]
    alpha = img[:, :, 3:4].astype(np.float32) / 255.0
    roi = frame[y0:y1, x0:x1].astype(np.float32)
    frame[y0:y1, x0:x1] = (alpha * img[:, :, :3] + (1 - alpha) * roi).astype(np.uint8)


# ---------- Reconnaissance des gestes ----------
def _d(a, b):
    return float(np.hypot(a.x - b.x, a.y - b.y))


def finger_states(lm):
    """Pour index/majeur/annulaire/auriculaire : True si le doigt est tendu.
    Tendu = le bout est plus loin du poignet que l'articulation PIP (indépendant de l'orientation)."""
    wrist = lm[0]
    return [_d(lm[tip], wrist) > _d(lm[pip], wrist) * 1.1
            for tip, pip in ((8, 6), (12, 10), (16, 14), (20, 18))]


CFG = {"thumb_ext": 0.6, "heart_tol": 1.0}  # pouce tendu si distance(bout du pouce, base de l'index) > thumb_ext x taille de la paume


def metrics(lm):
    """Mesures utilisées pour reconnaître les gestes (affichées dans l'aperçu pour le debug)."""
    hand_size = _d(lm[0], lm[9]) or 1e-6  # poignet -> base du majeur
    return {
        "ext": finger_states(lm),                                    # index, majeur, annulaire, auriculaire
        "thumb_ext": _d(lm[4], lm[5]) / hand_size,                  # éloignement du pouce par rapport au poing
        "thumb_up": (lm[0].y - lm[4].y) / hand_size,                # hauteur du bout du pouce au-dessus du poignet
        "thumb_order": lm[4].y < lm[3].y < lm[2].y,                 # pouce dressé (bout au-dessus des articulations)
    }


def classify(lm):
    m = metrics(lm)
    ext = m["ext"]
    thumb_out = m["thumb_ext"] > CFG["thumb_ext"]
    thumb_up = m["thumb_order"] and m["thumb_up"] > 0.6

    if thumb_up and thumb_out and not any(ext):
        return "thumbs_up"
    if all(ext) and thumb_out:
        return "open_palm"
    if ext[0] and ext[1] and not ext[2] and not ext[3]:
        return "victory"
    if ext[0] and ext[1] and ext[2] and not ext[3]:  # une seule main : index, majeur, annulaire levés
        return "w3"
    return None


HAND_CONNECTIONS = [(0, 1), (1, 2), (2, 3), (3, 4), (0, 5), (5, 6), (6, 7), (7, 8), (5, 9), (9, 10), (10, 11),
                    (11, 12), (9, 13), (13, 14), (14, 15), (15, 16), (13, 17), (17, 18), (18, 19), (19, 20), (0, 17)]
TIPS = {4: "P", 8: "I", 12: "M", 16: "R", 20: "A"}  # pouce, index, majeur, annulaire, auriculaire


def draw_debug(img, res, w, h):
    """Dessine le squelette (21 points) de chaque main détectée et les mesures de reconnaissance."""
    colors = [(0, 255, 0), (255, 200, 0)]
    for i, lm in enumerate(res.hand_landmarks or []):
        col = colors[i % 2]
        pts = [(int(p.x * w), int(p.y * h)) for p in lm]
        for a, b in HAND_CONNECTIONS:
            cv2.line(img, pts[a], pts[b], col, 2, cv2.LINE_AA)
        m = metrics(lm)
        folded = dict(zip((8, 12, 16, 20), m["ext"]))
        for k, (x, y) in enumerate(pts):
            ok_tip = folded.get(k, m["thumb_ext"] > CFG["thumb_ext"] if k == 4 else None)
            c = col if ok_tip is None else ((0, 255, 0) if ok_tip else (0, 0, 255))  # bout vert = tendu, rouge = replié
            cv2.circle(img, (x, y), 6 if k in TIPS else 3, c, -1, cv2.LINE_AA)
            if k in TIPS:
                cv2.putText(img, TIPS[k], (x + 8, y - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.6, c, 2, cv2.LINE_AA)
        side = res.handedness[i][0].category_name if res.handedness else "?"
        score = res.handedness[i][0].score if res.handedness else 0
        txt = (f"main {i} {side} {score:.2f} | I{int(m['ext'][0])} M{int(m['ext'][1])} R{int(m['ext'][2])} "
               f"A{int(m['ext'][3])} | pouce tendu {m['thumb_ext']:.2f} (seuil {CFG['thumb_ext']}) "
               f"haut {m['thumb_up']:.2f} | -> {classify(lm)}")
        cv2.putText(img, txt, (10, 28 + 26 * i), cv2.FONT_HERSHEY_SIMPLEX, 0.6, col, 2, cv2.LINE_AA)
    hm = heart_metrics(res.hand_landmarks or [], w, h)
    if hm:
        t = CFG["heart_tol"]
        cv2.putText(img, f"coeur : pouces {hm['thumbs']:.2f} (<{0.6 * t:.2f})  index {hm['index']:.2f} (<{0.8 * t:.2f})  "
                         f"ecart {hm['gap']:.2f} (>0.50)  -> {'OUI' if hm['ok'] else 'non'}",
                    (10, 28 + 26 * 2), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 255) if hm["ok"] else (200, 200, 200), 2,
                    cv2.LINE_AA)


def heart_metrics(hands, w, h):
    """Mesures du « coeur à deux mains », en longueurs de paume (None s'il n'y a pas deux mains).
    Coeur = bouts des pouces qui se touchent (en bas), bouts des index qui se touchent (en haut),
    et ces deux points bien séparés (sinon ce sont deux mains simplement jointes)."""
    if len(hands) < 2:
        return None
    a, b = hands[:2]
    P = lambda lm, i: np.array([lm[i].x * w, lm[i].y * h])
    palm = (np.linalg.norm(P(a, 9) - P(a, 0)) + np.linalg.norm(P(b, 9) - P(b, 0))) / 2 or 1e-6
    thumbs = np.linalg.norm(P(a, 4) - P(b, 4)) / palm
    index = np.linalg.norm(P(a, 8) - P(b, 8)) / palm
    gap = np.linalg.norm((P(a, 4) + P(b, 4)) / 2 - (P(a, 8) + P(b, 8)) / 2) / palm
    tol = CFG["heart_tol"]
    return {"thumbs": thumbs, "index": index, "gap": gap,
            "ok": thumbs < 0.6 * tol and index < 0.8 * tol and gap > 0.5}


def two_hands_heart(hands, w, h):
    """Retourne (points des deux mains, taille englobante en pixels) si les deux mains forment un coeur, sinon None."""
    m = heart_metrics(hands, w, h)
    if not m or not m["ok"]:
        return None
    pts = hands[0] + hands[1]
    xs, ys = [p.x * w for p in pts], [p.y * h for p in pts]
    return pts, max(max(xs) - min(xs), max(ys) - min(ys)) * 1.1


def two_v_w(hands, w, h, max_gap=2.5):
    """Deux mains en V côte à côte forment un « W ».
    Retourne (points des deux mains, taille englobante en pixels) ou None.
    Condition : les deux mains font un V et leurs centres sont proches (< max_gap longueurs de paume)."""
    if len(hands) < 2 or any(classify(lm) != "victory" for lm in hands[:2]):
        return None
    centers, palms = [], []
    for lm in hands[:2]:
        centers.append(np.array([np.mean([p.x for p in lm]) * w, np.mean([p.y for p in lm]) * h]))
        palms.append(float(np.hypot((lm[9].x - lm[0].x) * w, (lm[9].y - lm[0].y) * h)))
    if np.linalg.norm(centers[0] - centers[1]) > max_gap * max(palms):
        return None
    pts = hands[0] + hands[1]
    xs, ys = [p.x * w for p in pts], [p.y * h for p in pts]
    return pts, max(max(xs) - min(xs), max(ys) - min(ys)) * 1.15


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


class HandFollower:
    """Position/taille lissées de la main (centre de la boîte englobante des 21 points)."""

    def __init__(self, smooth=0.6, lost_after=0.4):
        self.smooth, self.lost_after = smooth, lost_after
        self.state, self.last_seen = None, 0.0

    def update(self, landmarks, w, h, scale, span=None):
        now = time.time()
        if landmarks:
            xs, ys = [p.x * w for p in landmarks], [p.y * h for p in landmarks]
            cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
            palm = float(np.linalg.norm([(landmarks[9].x - landmarks[0].x) * w,
                                         (landmarks[9].y - landmarks[0].y) * h,
                                         (landmarks[9].z - landmarks[0].z) * w]))  # z a la même échelle que x
            size = span if span else palm * scale
            new = np.array([cx, cy, size])
            self.state = new if self.state is None else self.smooth * new + (1 - self.smooth) * self.state
            self.last_seen = now
        elif self.state is not None and now - self.last_seen > self.lost_after:
            self.state = None
        return self.state


class LatestFrame:
    """Lit la webcam dans un thread et ne garde que la dernière image.
    Le traitement ne travaille ainsi jamais sur des images périmées (pas de file d'attente, donc pas de retard cumulé)."""

    def __init__(self, cap):
        self.cap, self.frame, self.seq, self.stopped = cap, None, 0, False
        self.cond = threading.Condition()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _run(self):
        while not self.stopped:
            ok, frame = self.cap.read()
            with self.cond:
                if not ok:
                    self.stopped = True
                else:
                    self.frame, self.seq = frame, self.seq + 1
                self.cond.notify_all()

    def get(self, last_seq, timeout=2.0):
        """Attend une image plus récente que last_seq. Retourne (image, numéro) ou (None, last_seq)."""
        with self.cond:
            self.cond.wait_for(lambda: self.seq != last_seq or self.stopped, timeout)
            if self.seq == last_seq:
                return None, last_seq
            return self.frame, self.seq

    def stop(self):
        self.stopped = True
        self.thread.join(timeout=1.0)


def n_cam(grabber, seq_start):
    """Nombre d'images réellement produites par la webcam depuis seq_start."""
    return grabber.seq - seq_start


# ---------- Principal ----------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--camera", type=int, default=1, help="index de la webcam")
    ap.add_argument("--width", type=int, default=1280)
    ap.add_argument("--height", type=int, default=720)
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--mode", choices=("thumb", "follow", "gesture"), default="thumb",
                    help="thumb : le modèle 3D apparaît sur ta main quand tu fais un pouce levé ; "
                         "follow : il remplace ta main en permanence et tourne en 3D comme elle ; "
                         "gesture : emoji 2D fixe selon le geste")
    ap.add_argument("--scale", type=float, default=3.5, help="mode follow : taille du pouce (multiple de la longueur de la paume)")
    ap.add_argument("--smooth", type=float, default=0.6, help="mode follow : réactivité (0 lent/fluide, 1 brut)")
    ap.add_argument("--model", default=DEFAULT_MODEL,
                    help="fichier 3D (.glb, .gltf, .obj) ; 'builtin' : pouce levé généré par le code")
    ap.add_argument("--model-rot", default=None,
                    help="correction d'orientation du modèle en degrés rx,ry,rz (défaut : 90,0,0 pour le dino, sinon 0,0,0)")
    ap.add_argument("--w-image", default=DEFAULT_W_IMAGE,
                    help="image affichée quand tu fais le W à deux mains (PNG avec transparence ou JPG) ; "
                         "'none' : affiche le modèle 3D comme pour les autres gestes")
    ap.add_argument("--flat", action="store_true", help="mode follow : image 2D au lieu du modèle 3D")
    ap.add_argument("--flip-hand", action="store_true", help="inverse la face du modèle (si on voit son dos)")
    ap.add_argument("--detect-width", type=int, default=640,
                    help="largeur de l'image envoyée au détecteur de mains (plus petit = plus rapide ; 0 = taille réelle)")
    ap.add_argument("--stats", action="store_true",
                    help="affiche toutes les 5 s les images/s et le temps de traitement par image (diagnostic du lag)")
    ap.add_argument("--stable", type=int, default=5, help="images stables avant affichage")
    ap.add_argument("--triggers", default="thumbs_up,w,heart",
                    help="mode thumb : gestes qui affichent le modèle, séparés par des virgules "
                         "(thumbs_up = pouce levé, w = deux V collés côte à côte, heart = coeur à deux mains, "
                         "w3 = trois doigts d'une main, open_palm, victory)")
    ap.add_argument("--heart-tol", type=float, default=CFG["heart_tol"],
                    help="tolérance du coeur à deux mains : plus grand = plus facile à déclencher (voir les mesures avec --preview)")
    ap.add_argument("--thumb-ext", type=float, default=CFG["thumb_ext"],
                    help="seuil de pouce tendu (plus haut = pouce levé plus strict). Voir la valeur mesurée avec --preview")
    ap.add_argument("--hold", type=float, default=1.0, help="secondes d'affichage après le geste")
    ap.add_argument("--size", type=int, default=200, help="taille de l'emoji en pixels")
    ap.add_argument("--preview", action="store_true", help="fenêtre d'aperçu locale")
    ap.add_argument("--no-vcam", action="store_true", help="test sans caméra virtuelle (aperçu seul)")
    args = ap.parse_args()
    CFG["thumb_ext"] = args.thumb_ext
    CFG["heart_tol"] = args.heart_tol

    emojis = load_emojis()
    detector = vision.HandLandmarker.create_from_options(vision.HandLandmarkerOptions(
        base_options=BaseOptions(model_asset_path=MODEL),
        running_mode=vision.RunningMode.VIDEO,
        num_hands=2,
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
                     "-> OBS Studio doit être installé, et sa caméra virtuelle ne doit pas être démarrée dans OBS.")
        print(f"Caméra virtuelle : {cam.device} ({w}x{h}@{args.fps}). Choisis-la dans Meet.")

    triggers = {t.strip() for t in args.triggers.split(",") if t.strip()}
    deb = Debouncer(args.stable, args.hold)
    follower = HandFollower(args.smooth)
    renderer = smoother = None
    if args.mode == "thumb" or (args.mode == "follow" and not args.flat):
        if args.model_rot is None:
            args.model_rot = "90,0,0" if os.path.basename(args.model).lower() == "dino.glb" else "0,0,0"
        if args.model != "builtin" and not os.path.exists(args.model):
            sys.exit(f"Modèle 3D introuvable : {args.model}")
        renderer = Renderer3D(load_mesh(None if args.model == "builtin" else args.model),
                              model_rot_deg=[float(v) for v in args.model_rot.split(",")])
        smoother = RotationSmoother(alpha=max(args.smooth, 0.05))
    w_image = None
    if args.w_image.lower() != "none":
        img = cv2.imread(args.w_image, cv2.IMREAD_UNCHANGED)
        if img is None:
            sys.exit(f"Image du W introuvable ou illisible : {args.w_image}")
        if img.ndim == 2:
            img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
        if img.shape[2] == 3:  # JPG : pas de transparence
            img = np.dstack([img, np.full(img.shape[:2], 255, np.uint8)])
        side = max(img.shape[:2])  # l'overlay attend un carré : on complète avec de la transparence
        canvas = np.zeros((side, side, 4), np.uint8)
        y0, x0 = (side - img.shape[0]) // 2, (side - img.shape[1]) // 2
        canvas[y0:y0 + img.shape[0], x0:x0 + img.shape[1]] = img
        w_image = canvas
    show_preview = args.preview or args.no_vcam
    t0 = time.time()
    black = 0
    grabber, seq, n = LatestFrame(cap), 0, 0
    stat_t, stat_n, stat_proc, seq_start = time.time(), 0, 0.0, 0
    dw = args.detect_width if 0 < args.detect_width < w else 0
    try:
        while True:
            frame, seq = grabber.get(seq)
            if frame is None:
                if grabber.stopped:
                    break
                continue
            n += 1
            t_start = time.time()
            if n % 10 == 0:  # contrôle de l'image noire : pas à chaque image (coûteux)
                black = black + 10 if frame[::8, ::8].mean() < 2 else 0
                if black == 90:
                    print("ATTENTION : image noire depuis 3 s. La webcam est peut-etre utilisee par une autre "
                          "application (OBS, Meet, Teams...) ou ce n'est pas la bonne camera (--camera N).")
            small = cv2.resize(frame, (dw, int(h * dw / w)), interpolation=cv2.INTER_AREA) if dw else frame
            rgb = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)
            res = detector.detect_for_video(
                mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb), int((time.time() - t0) * 1000))

            hands = res.hand_landmarks or []
            lms = hands[0] if hands else None
            if args.mode == "thumb":
                heart_hit, w_hit = two_hands_heart(hands, w, h), two_v_w(hands, w, h)
                if heart_hit:
                    gesture = "heart"
                    track, span = heart_hit
                elif w_hit:
                    gesture = "w"
                    track, span = w_hit
                else:
                    gesture = classify(lms) if lms else None
                    track, span = lms, None
                active = deb.update(gesture)
                pos = follower.update(track, w, h, args.scale, span)
                if active == "heart" and "heart" in triggers and pos is not None:
                    size = max(int(pos[2]), 60)
                    overlay(frame, emojis["heart"], int(pos[0] - size / 2), int(pos[1] - size / 2), size)
                elif active == "w" and w_image is not None and active in triggers and pos is not None:
                    size = max(int(pos[2]), 60)
                    overlay(frame, w_image, int(pos[0] - size / 2), int(pos[1] - size / 2), size)
                elif active in triggers and pos is not None:
                    if active == "w":
                        R = np.eye(3)  # W à deux mains : le modèle reste droit
                    elif lms:
                        R = hand_rotation(res.hand_world_landmarks[0], res.handedness[0][0].category_name,
                                          args.flip_hand)
                    else:
                        R = smoother.R if smoother.R is not None else np.eye(3)
                    sprite = renderer.render(smoother.update(roll_only(R)))
                    size = max(int(pos[2]), 60)
                    overlay(frame, sprite, int(pos[0] - size / 2), int(pos[1] - size / 2), size)
                else:
                    active = None
                    smoother.reset()
            elif args.mode == "follow":
                gesture = "follow"
                pos = follower.update(lms, w, h, args.scale)
                active = "thumbs_up" if pos is not None else None
                if pos is None and smoother:
                    smoother.reset()
                if pos is not None:
                    size = max(int(pos[2]), 60)
                    if renderer:
                        if res.hand_world_landmarks:
                            R = smoother.update(hand_rotation(res.hand_world_landmarks[0],
                                                              res.handedness[0][0].category_name, args.flip_hand))
                        else:  # main perdue une image : on garde la dernière orientation
                            R = smoother.R if smoother.R is not None else np.eye(3)
                        sprite = renderer.render(R)
                    else:
                        sprite = emojis["thumbs_up"]
                    overlay(frame, sprite, int(pos[0] - size / 2), int(pos[1] - size / 2), size)
            else:
                gesture = classify(lms) if lms else None
                active = deb.update(gesture)
                if active in emojis:
                    overlay(frame, emojis[active], 30, 30, args.size)

            if cam:
                cam.send(frame)  # pas de pause : le rythme est donné par l'arrivée des images de la webcam
            if args.stats:
                stat_n, stat_proc = stat_n + 1, stat_proc + (time.time() - t_start)
                if time.time() - stat_t >= 5:
                    el = time.time() - stat_t
                    print(f"[stats] {stat_n / el:.1f} images/s | traitement {stat_proc / stat_n * 1000:.0f} ms/image "
                          f"(webcam: {n_cam(grabber, seq_start) / el:.1f} images/s)")
                    stat_t, stat_n, stat_proc, seq_start = time.time(), 0, 0.0, seq
            if show_preview:
                dbg = frame.copy()                      # le squelette n'apparaît que dans l'aperçu, jamais dans Meet
                draw_debug(dbg, res, w, h)
                cv2.putText(dbg, f"mains: {len(hands)} | geste: {gesture} | actif: {active}", (10, h - 15),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)
                cv2.imshow("preview (q pour quitter)", dbg)
                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break
    except KeyboardInterrupt:
        pass
    finally:
        grabber.stop()
        cap.release()
        if cam:
            cam.close()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
