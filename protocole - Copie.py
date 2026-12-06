"""Session d'enregistrement guidée : le programme dit quoi faire, et note les phases.

Usage :
    python protocole.py --phyphox http://192.168.1.10:8080
    python protocole.py --phyphox http://192.168.1.10:8080 --audio-test   (garde le son des seuls tests de mots)
    python protocole.py --rapide       (version courte de 2 min pour vérifier que tout marche)

Pendant la session : touche  t  = Tobie bouge,  q  = arrêter.
"""
import argparse
import os
import sys
import time
from datetime import datetime

from schema import EcrivainJsonl, mesure

MOTS_TEST = ["tomate", "parapluie", "j'ai soif", "toilettes", "oui", "non"]

PROTOCOLE = [
    # (prise, phase = vérité terrain, consigne, durée s, enregistrer_son_test)
    ("R1", "calme", "Allonge-toi et ne bouge plus.", 120, False),
    ("R2", "calme", "Reste calme, immobile.", 60, False),
    ("R2", "agitation_legere", "Petits mouvements : bras, jambes, tu te grattes...", 60, False),
    ("R2", "agitation_forte", "Retourne-toi plusieurs fois, bouge franchement.", 60, False),
    ("R2", "lever", "ASSIEDS-TOI au bord du canapé et reste assise.", 30, False),
    ("PAUSE", "pause", "Repos : remets-toi allongée tranquillement.", 30, False),
    ("R3", "silence", "Silence total.", 30, False),
    ("R3", "parole_forte", "Parle FORT, comme quelqu'un qui appelle (sans crier).", 30, False),
    ("R3", "toux", "Tousse 3 fois, espacé.", 20, False),
] + [("R3", f"mot:{m}", f"Dis 3 fois, en laissant 2 s entre chaque : « {m} »", 12, True) for m in MOTS_TEST] + [
    ("R3", "phrases_sans_mot", "Dis des phrases ordinaires : « il fait froid ce soir », « je vais promener le chien »...", 30, True),
    ("R3", "parole_normale", "Parle à voix normale de ce que tu veux.", 30, False),
    ("R3", "silence_fin", "Silence total.", 30, False),
]

PROTOCOLE_RAPIDE = [("TEST", "calme", "Ne bouge plus.", 30, False),
                    ("TEST", "agitation_forte", "Bouge franchement.", 30, False),
                    ("TEST", "parole_forte", "Parle fort.", 20, False)]


def bip(freq=880, ms=250):
    try:
        import winsound
        winsound.Beep(freq, ms)
    except Exception:
        print("\a", end="", flush=True)


def touche():
    """Lecture clavier non bloquante (Windows)."""
    try:
        import msvcrt
        if msvcrt.kbhit():
            return msvcrt.getwch().lower()
    except Exception:
        pass
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--phyphox", default="http://192.168.1.10:8080")
    ap.add_argument("--camera", type=int, default=0)
    ap.add_argument("--audio-test", action="store_true",
                    help="garde le son UNIQUEMENT pendant les phases de test des mots (développement)")
    ap.add_argument("--sans-accel", action="store_true")
    ap.add_argument("--sans-micro", action="store_true")
    ap.add_argument("--sans-radar", action="store_true")
    ap.add_argument("--rapide", action="store_true")
    a = ap.parse_args()

    dossier = os.path.join("data", datetime.now().strftime("session_%Y%m%d_%H%M%S"))
    os.makedirs(dossier, exist_ok=True)
    phases = EcrivainJsonl(os.path.join(dossier, "phases.jsonl"))
    protocole = PROTOCOLE_RAPIDE if a.rapide else PROTOCOLE
    print(f"\n=== Session : {dossier}  ({sum(p[3] for p in protocole) // 60} min environ) ===\n")

    from capteurs import Accelero, Micro, RadarSim
    acc = mic = radar = None
    ecr_mic = ecr_radar = None

    if not a.sans_radar:
        try:
            ecr_radar = EcrivainJsonl(os.path.join(dossier, "radar.jsonl"))
            radar = RadarSim(ecr_radar, camera=a.camera)
            print("1) Cadrage : oriente le PC vers le canapé (fenêtre 15 s, touche q pour finir)")
            radar.cadrage(15)
        except Exception as e:
            print(f"  ⚠ radar simulé désactivé : {e}"); radar = None
    if not a.sans_accel:
        acc = Accelero(a.phyphox, os.path.join(dossier, "accel.csv"))
    if not a.sans_micro:
        try:
            ecr_mic = EcrivainJsonl(os.path.join(dossier, "micro.jsonl"))
            wav = os.path.join(dossier, "test_mots.wav") if a.audio_test else None
            mic = Micro(ecr_mic, chemin_wav=wav)
        except Exception as e:
            print(f"  ⚠ micro désactivé : {e}"); mic = None

    input("\n2) Pose le téléphone sur le canapé, à côté de toi. Puis appuie sur Entrée pour démarrer...")
    for c in (acc, radar):
        if c: c.start()
    if mic: mic.demarrer()
    time.sleep(2)
    if acc and acc.erreur:
        print(f"  ⚠ {acc.erreur}")

    tobie = 0
    try:
        for prise, phase, consigne, duree, son_test in protocole:
            if mic: mic.enregistrer_test = son_test
            phases.ecrire(mesure("protocole", "phase", evenement="debut",
                                 valeurs={"prise": prise, "phase": phase, "duree_s": duree}))
            bip()
            print(f"\n[{prise}] >>> {consigne}")
            fin = time.time() + duree
            while time.time() < fin:
                k = touche()
                if k == "t":
                    tobie += 1
                    phases.ecrire(mesure("protocole", "evenement", evenement="tobie_bouge"))
                    print("   (Tobie noté)")
                elif k == "q":
                    raise KeyboardInterrupt
                reste = int(fin - time.time())
                print(f"\r   {reste:3d} s  | accel {acc.n if acc else '-'}  radar {radar.n if radar else '-'}"
                      f"  micro {ecr_mic.n if ecr_mic else '-'}   ", end="", flush=True)
                time.sleep(0.2)
            phases.ecrire(mesure("protocole", "phase", evenement="fin", valeurs={"prise": prise, "phase": phase}))
        bip(1200, 600)
    except KeyboardInterrupt:
        print("\n  Session arrêtée.")
    finally:
        if mic: mic.enregistrer_test = False; mic.arreter()
        for c in (acc, radar):
            if c: c.arreter()
        time.sleep(1)
        for e in (phases, ecr_mic, ecr_radar):
            if e: e.fermer()

    print("\n\n=== RÉSUMÉ (à m'envoyer) ===")
    print(f"Dossier          : {dossier}")
    if acc:
        print(f"Accéléro         : {acc.n} échantillons  ({acc.n / max(1, sum(p[3] for p in protocole)):.0f} Hz env.)"
              f"  buffers={acc.noms[:4] if acc.noms else '?'}  erreur={acc.erreur}")
        if acc.n == 0 and acc.noms:
            print(f"                   buffers trouvés dans phyphox : {acc.noms[4]}")
    print(f"Micro            : {ecr_mic.n if ecr_mic else 0} secondes d'indicateurs (aucun son gardé"
          f"{' sauf test_mots.wav' if a.audio_test else ''})")
    print(f"Radar simulé     : {radar.n if radar else 0} mesures  erreur={radar.erreur if radar else '-'}")
    print(f"Tobie            : {tobie} mouvement(s) noté(s)")
    print("Ensuite : python analyse_rapide.py " + dossier)


if __name__ == "__main__":
    sys.exit(main())
