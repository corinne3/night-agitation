"""Mode « nuage de points » simulé : la webcam en déduit une POSTURE GROSSIÈRE, comme le ferait
un radar 60 GHz à nuage de points (version Raspberry Pi). AUCUNE image n'est gardée.

Sorties (comme un radar à nuage de points) : posture (couche / assis / debout / sol),
hauteur du haut du corps, angle du tronc, déplacement latéral. Pas de squelette détaillé.

Installation (une fois) :
  pip install mediapipe
  Télécharger le modèle (≈5 Mo) dans models/ :
  https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/latest/pose_landmarker_lite.task

Test seul : python posture.py      (affiche la posture en direct, q pour quitter)
"""
import math
import threading
import time

import numpy as np

from schema import mesure

MODELE = "models/pose_landmarker_lite.task"
SEUIL_SOL = 0.10   # hanches plus basses que sur le canapé de 10 % de l'image (PC à ~3 m)
# indices MediaPipe Pose
EPAULES, HANCHES, GENOUX, CHEVILLES = (11, 12), (23, 24), (25, 26), (27, 28)


def _milieu(lm, paire):
    a, b = lm[paire[0]], lm[paire[1]]
    return np.array([(a.x + b.x) / 2, (a.y + b.y) / 2]), min(a.visibility, b.visibility)


def classer(lm, ref_hanche_y=None):
    """Règles simples et lisibles -> posture grossière + variables."""
    S, vs = _milieu(lm, EPAULES)
    H, vh = _milieu(lm, HANCHES)
    K, vk = _milieu(lm, GENOUX)
    tronc = S - H
    angle = math.degrees(math.atan2(abs(tronc[0]), abs(tronc[1]) + 1e-6))   # 0° = vertical
    long_tronc = float(np.linalg.norm(tronc)) + 1e-6
    if angle > 55:                                   # tronc horizontal
        posture = "sol" if (ref_hanche_y is not None and H[1] - ref_hanche_y > SEUIL_SOL) else "couche"
    elif angle < 40:                                 # tronc vertical
        cuisse_horizontale = vk > 0.3 and abs(K[1] - H[1]) < 0.5 * long_tronc
        posture = "assis" if cuisse_horizontale else "debout"
    else:
        posture = "assis"                            # entre les deux : en train de se redresser
    return posture, {"angle_tronc": round(angle, 1), "hauteur": round(1 - float(S[1]), 3),
                     "hanche_x": round(float(H[0]), 3), "hanche_y": round(float(H[1]), 3),
                     "visibilite": round(float(min(vs, vh)), 2)}


class PostureCam(threading.Thread):
    def __init__(self, ecrivain, camera=0, periode=0.2, modele=MODELE, ecrivain_radar=None):
        super().__init__(daemon=True)
        import cv2
        import mediapipe as mp
        from mediapipe.tasks import python as mpt
        from mediapipe.tasks.python import vision
        self.cv2, self.mp, self.ecrivain, self.camera, self.periode = cv2, mp, ecrivain, camera, periode
        opts = vision.PoseLandmarkerOptions(base_options=mpt.BaseOptions(model_asset_path=modele),
                                            running_mode=vision.RunningMode.VIDEO, num_poses=1)
        self.detecteur = vision.PoseLandmarker.create_from_options(opts)
        self.stop_evt, self.n, self.erreur, self.derniere = threading.Event(), 0, None, None
        self.ecrivain_radar, self.prec = ecrivain_radar, None   # même caméra -> aussi les sorties « radar »
        self.ref_y, self.ref_x, self._refs = None, None, []

    def run(self):
        cv2 = self.cv2
        cap = cv2.VideoCapture(self.camera, cv2.CAP_DSHOW) if hasattr(cv2, "CAP_DSHOW") else cv2.VideoCapture(self.camera)
        if not cap.isOpened():
            self.erreur = "webcam introuvable"; return
        t0 = time.time()
        while not self.stop_evt.is_set():
            ok, frame = cap.read()
            if not ok:
                time.sleep(0.1); continue
            petit = cv2.resize(frame, (320, 240))
            if self.ecrivain_radar is not None:                    # énergie de mouvement « type radar »
                g = cv2.GaussianBlur(cv2.cvtColor(cv2.resize(frame, (160, 120)), cv2.COLOR_BGR2GRAY), (5, 5), 0).astype(np.float32)
                if self.prec is not None:
                    d = np.abs(g - self.prec); masque = d > 15
                    cy = float(np.nonzero(masque)[0].mean() / 120) if masque.sum() > 20 else None
                    self.ecrivain_radar.ecrire(mesure("radar", indice=round(float(d.mean()), 3), valeurs={
                        "energie_mouvement": round(float(d.mean()), 3), "fraction_mobile": round(float(masque.mean()), 4),
                        "cx": None, "cy": None if cy is None else round(cy, 3), "ecart_reference": None}))
                self.prec = g
            rgb = cv2.cvtColor(petit, cv2.COLOR_BGR2RGB)
            del frame, petit                                       # l'image n'est jamais gardée
            res = self.detecteur.detect_for_video(self.mp.Image(image_format=self.mp.ImageFormat.SRGB, data=rgb),
                                                  int((time.time() - t0) * 1000))
            del rgb
            if res.pose_landmarks:
                posture, v = classer(res.pose_landmarks[0], self.ref_y)
                if self.ref_y is None and posture == "couche":    # référence : position couchée du début
                    self._refs.append((v["hanche_y"], v["hanche_x"]))
                    if len(self._refs) >= 25:
                        self.ref_y = float(np.median([r[0] for r in self._refs]))
                        self.ref_x = float(np.median([r[1] for r in self._refs]))
                v["deplacement_lateral"] = round(abs(v["hanche_x"] - self.ref_x), 3) if self.ref_x else None
                self.ecrivain.ecrire(mesure("posture", indice=v["hauteur"], evenement=posture, valeurs=v))
            else:
                self.ecrivain.ecrire(mesure("posture", evenement="absent", valeurs={}))
            self.n += 1
            self.derniere = res.pose_landmarks[0] if res.pose_landmarks else None
            time.sleep(self.periode)
        cap.release()

    def arreter(self):
        self.stop_evt.set()


VISAGE, TETE = 0, (0,)


def diagnostic_cadrage(lm):
    """Renvoie (ok, consigne vocale). lm = points MediaPipe ou None."""
    if lm is None:
        return False, "Je ne te vois pas. Mets-toi dans le champ de la caméra."
    vis = lambda idx: all(lm[i].visibility > 0.5 and 0.02 < lm[i].x < 0.98 and 0.02 < lm[i].y < 0.98 for i in idx)
    if not vis(CHEVILLES):
        return False, "Je ne vois pas tes pieds. Recule le PC, ou incline-le un peu vers le bas."
    if not vis((VISAGE,) + EPAULES):
        return False, "Je ne vois pas ta tête. Incline le PC un peu vers le haut."
    if not vis(HANCHES):
        return False, "Je vois mal ton corps. Recule un peu le PC."
    return True, "C'est bon, je vois tout ton corps."


def verifier_cadrage(cam, voix, delai_max=90, intervalle=7):
    """Guide à la voix jusqu'à voir tout le corps pendant ~3 s. cam = PostureCam déjà lancée."""
    debut, dernier_msg, ok_depuis = time.time(), 0, None
    while time.time() - debut < delai_max:
        ok, consigne = diagnostic_cadrage(cam.derniere)
        if ok:
            ok_depuis = ok_depuis or time.time()
            if time.time() - ok_depuis > 3:
                voix.dire(consigne); return True
        else:
            ok_depuis = None
            if time.time() - dernier_msg > intervalle:
                voix.dire(consigne); dernier_msg = time.time()
        time.sleep(0.2)
    voix.dire("Je n'arrive pas à voir tout ton corps. On continue quand même.")
    return False


if __name__ == "__main__":
    # test en direct : affiche seulement le texte de la posture (aucune image enregistrée)
    import cv2
    import mediapipe as mp
    from mediapipe.tasks import python as mpt
    from mediapipe.tasks.python import vision
    det = vision.PoseLandmarker.create_from_options(vision.PoseLandmarkerOptions(
        base_options=mpt.BaseOptions(model_asset_path=MODELE), running_mode=vision.RunningMode.VIDEO))
    cap = cv2.VideoCapture(0)
    t0 = time.time()
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        res = det.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb), int((time.time() - t0) * 1000))
        txt = classer(res.pose_landmarks[0])[0] if res.pose_landmarks else "personne absente"
        cv2.putText(frame, f"posture : {txt}", (20, 40), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (0, 255, 0), 3)
        cv2.imshow("Posture (rien n'est enregistre) - q pour quitter", frame)
        if cv2.waitKey(1) & 0xFF == ord("q"):
            break
    cap.release(); cv2.destroyAllWindows()
