"""Les 3 capteurs, chacun dans son thread, tous sur la même horloge.

- Accelero : téléphone phyphox en Wi-Fi (simule la pochette Bluetooth sous le matelas)
- Micro    : micro du PC -> indicateurs par seconde. AUCUN son enregistré
             (sauf option --audio-test : uniquement pendant les phases de test des mots)
- Radar    : webcam du PC -> uniquement des sorties "type radar". AUCUNE image enregistrée
"""
import csv
import threading
import time
import wave

import numpy as np
import requests

from schema import mesure, maintenant


# ---------------------------------------------------------------- ACCÉLÉRO
class Accelero(threading.Thread):
    def __init__(self, url, chemin_csv, periode=0.2):
        super().__init__(daemon=True)
        self.url, self.chemin, self.periode = url.rstrip("/"), chemin_csv, periode
        self.stop_evt = threading.Event()
        self.n = 0
        self.erreur = None
        self.noms = None

    def _detecter_buffers(self):
        """Trouve les noms des buffers (temps, X, Y, Z) dans la config phyphox."""
        try:
            cfg = requests.get(self.url + "/config", timeout=3).json()
            noms = [b["name"] for b in cfg.get("buffers", [])]
        except Exception:
            noms = []
        t = next((n for n in noms if "time" in n.lower()), "acc_time")
        x = next((n for n in noms if n.lower().endswith("x")), "accX")
        y = next((n for n in noms if n.lower().endswith("y")), "accY")
        z = next((n for n in noms if n.lower().endswith("z")), "accZ")
        return t, x, y, z, noms

    def run(self):
        t, x, y, z, tous = self._detecter_buffers()
        self.noms = (t, x, y, z, tous)
        try:
            requests.get(self.url + "/control?cmd=clear", timeout=3)
            requests.get(self.url + "/control?cmd=start", timeout=3)
        except Exception as e:
            self.erreur = f"phyphox injoignable : {e}"
            return
        dernier, offset = 0.0, None
        with open(self.chemin, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["ts", "ax", "ay", "az"])
            while not self.stop_evt.is_set():
                try:
                    q = f"{t}={dernier}&{x}={dernier}|{t}&{y}={dernier}|{t}&{z}={dernier}|{t}"
                    b = requests.get(self.url + "/get?" + q, timeout=2).json()["buffer"]
                    T, X, Y, Z = (b[k]["buffer"] for k in (t, x, y, z))
                    for ti, xi, yi, zi in zip(T, X, Y, Z):
                        if None in (ti, xi, yi, zi):
                            continue
                        if offset is None:  # cale le temps phyphox sur l'horloge commune
                            offset = maintenant() - ti
                        w.writerow([round(ti + offset, 4), xi, yi, zi])
                        self.n += 1
                        dernier = max(dernier, ti)
                    f.flush()
                except Exception as e:
                    self.erreur = f"lecture phyphox : {e}"
                time.sleep(self.periode)
        try:
            requests.get(self.url + "/control?cmd=stop", timeout=3)
        except Exception:
            pass

    def arreter(self):
        self.stop_evt.set()


# ---------------------------------------------------------------- MICRO
class Micro:
    """Calcule des indicateurs chaque seconde, puis jette le son."""

    def __init__(self, ecrivain, fs=16000, chemin_wav=None):
        import sounddevice as sd
        self.sd, self.ecrivain, self.fs = sd, ecrivain, fs
        self.tampon = []
        self.enregistrer_test = False      # activé seulement pendant le test des mots
        self.wav = None
        if chemin_wav:
            self.wav = wave.open(chemin_wav, "wb")
            self.wav.setnchannels(1); self.wav.setsampwidth(2); self.wav.setframerate(fs)
        self.flux = sd.InputStream(samplerate=fs, channels=1, blocksize=fs // 10,
                                   dtype="float32", callback=self._cb)
        self.erreur = None

    def _cb(self, data, frames, t, status):
        bloc = data[:, 0].copy()
        if self.wav is not None and self.enregistrer_test:
            self.wav.writeframes((np.clip(bloc, -1, 1) * 32767).astype("<i2").tobytes())
        self.tampon.append(bloc)
        if len(self.tampon) >= 10:          # 1 seconde
            s = np.concatenate(self.tampon); self.tampon = []
            self.ecrivain.ecrire(mesure("micro", indice=None, valeurs=self.indicateurs(s)))
            # s est ensuite perdu : rien n'est conservé

    def indicateurs(self, s):
        rms = float(np.sqrt(np.mean(s ** 2)) + 1e-10)
        spec = np.abs(np.fft.rfft(s * np.hanning(len(s)))) ** 2
        f = np.fft.rfftfreq(len(s), 1 / self.fs)
        tot = spec.sum() + 1e-12
        bande = lambda a, b: float(spec[(f >= a) & (f < b)].sum() / tot)
        # niveau sur 10 sous-blocs de 100 ms : distingue son bref et son prolongé
        sous = s.reshape(10, -1)
        db_sous = 20 * np.log10(np.sqrt((sous ** 2).mean(axis=1)) + 1e-10)
        return {"db": round(float(20 * np.log10(rms)), 2),
                "db_max_100ms": round(float(db_sous.max()), 2),
                "db_min_100ms": round(float(db_sous.min()), 2),
                "grave": round(bande(0, 300), 4), "medium": round(bande(300, 3000), 4),
                "aigu": round(bande(3000, 8000), 4),
                "centroide_hz": round(float((f * spec).sum() / tot), 1),
                "zcr": round(float(np.mean(np.abs(np.diff(np.sign(s)))) / 2), 4)}

    def demarrer(self):
        self.flux.start()

    def arreter(self):
        self.flux.stop(); self.flux.close()
        if self.wav is not None:
            self.wav.close()


# ---------------------------------------------------------------- RADAR SIMULÉ
class RadarSim(threading.Thread):
    """Webcam -> uniquement ce qu'un radar bon marché fournit. Aucune image gardée."""

    def __init__(self, ecrivain, camera=0, periode=0.2):
        super().__init__(daemon=True)
        import cv2
        self.cv2, self.ecrivain, self.camera, self.periode = cv2, ecrivain, camera, periode
        self.stop_evt = threading.Event()
        self.n = 0
        self.erreur = None

    def ouvrir(self):
        cv2 = self.cv2
        cap = cv2.VideoCapture(self.camera, cv2.CAP_DSHOW) if hasattr(cv2, "CAP_DSHOW") else cv2.VideoCapture(self.camera)
        if not cap.isOpened():
            cap = cv2.VideoCapture(self.camera)
        return cap

    def _pretraiter(self, frame):
        cv2 = self.cv2
        g = cv2.cvtColor(cv2.resize(frame, (160, 120)), cv2.COLOR_BGR2GRAY)
        return cv2.GaussianBlur(g, (5, 5), 0)

    def run(self):
        cap = self.ouvrir()
        if not cap.isOpened():
            self.erreur = "webcam introuvable"
            return
        prec, ref = None, None
        while not self.stop_evt.is_set():
            ok, frame = cap.read()
            if not ok:
                self.erreur = "lecture webcam impossible"; time.sleep(0.2); continue
            g = self._pretraiter(frame).astype(np.float32)
            del frame                                  # l'image n'est jamais gardée
            if ref is None:
                ref = g.copy()
            if prec is not None:
                d = np.abs(g - prec)
                masque = d > 15
                frac = float(masque.mean())
                if masque.sum() > 20:
                    ys, xs = np.nonzero(masque)
                    cx, cy = float(xs.mean() / 160), float(ys.mean() / 120)
                else:
                    cx = cy = None
                ecart_ref = float(np.abs(g - ref).mean())  # "présence"/changement de scène
                self.ecrivain.ecrire(mesure("radar", indice=round(float(d.mean()), 3), valeurs={
                    "energie_mouvement": round(float(d.mean()), 3), "fraction_mobile": round(frac, 4),
                    "cx": None if cx is None else round(cx, 3), "cy": None if cy is None else round(cy, 3),
                    "ecart_reference": round(ecart_ref, 3)}))
                self.n += 1
            prec = g
            time.sleep(self.periode)
        cap.release()

    def cadrage(self, secondes=15):
        """Fenêtre d'aperçu pour orienter le PC (rien n'est enregistré)."""
        cv2 = self.cv2
        cap = self.ouvrir()
        if not cap.isOpened():
            print("  ⚠ webcam introuvable"); return False
        fin = time.time() + secondes
        while time.time() < fin:
            ok, frame = cap.read()
            if ok:
                cv2.putText(frame, f"Cadrage - {int(fin - time.time())} s - rien n'est enregistre",
                            (10, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2)
                cv2.imshow("Cadrage radar simule", frame)
            if cv2.waitKey(30) & 0xFF == ord("q"):
                break
        cap.release(); cv2.destroyAllWindows()
        return True

    def arreter(self):
        self.stop_evt.set()
