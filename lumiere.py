"""TÂCHE 5 — LUXMÈTRE : savoir s'il fait NUIT dans la chambre (idée reprise du projet de l'équipe).

Produit : un capteur BH1750 (~2-3 €) dans le boîtier. Démo : le capteur de lumière du TÉLÉPHONE, via phyphox
(expérience « Lumière » / « Light », accès à distance activé).
Attention : phyphox ne lance qu'UNE expérience à la fois -> pendant ce test, le téléphone ne fait pas l'accéléromètre.

À quoi ça sert :
  - NUIT (lumière < 10 lux) : veilleuse au sol très douce, voix à faible volume, sensibilité normale ;
  - LUMIÈRE ALLUMÉE en pleine nuit : quelqu'un s'est levé ou un soignant est entré -> information utile pour l'alerte ;
  - JOUR : pas de messages nocturnes (« il fait nuit... ») qui seraient faux.

Usage : python lumiere.py --phyphox http://192.168.1.10:8080        (affiche la lumière et le mode, Ctrl+C pour arrêter)
"""
import argparse
import time

import requests

SEUIL_NUIT_LUX = 10.0


def mode_lumiere(lux, heure=None):
    """Renvoie (mode, réglages) selon la lumière mesurée et l'heure."""
    heure = time.localtime().tm_hour if heure is None else heure
    nuit_horaire = heure >= 21 or heure < 7
    if lux is None:
        return "inconnu", {"veilleuse": "douce", "volume": 0.5}
    if lux < SEUIL_NUIT_LUX:
        return "nuit", {"veilleuse": "très douce (10 %)", "volume": 0.4}
    if nuit_horaire:
        return "lumière allumée la nuit", {"veilleuse": "éteinte", "volume": 0.6, "info_alerte": "lumière allumée"}
    return "jour", {"veilleuse": "éteinte", "volume": 0.7, "messages_nocturnes": False}


def trouver_buffers(url):
    cfg = requests.get(url + "/config", timeout=3).json()
    noms = [b["name"] for b in cfg.get("buffers", [])]
    t = next((n for n in noms if "time" in n.lower()), None)
    l = next((n for n in noms if any(k in n.lower() for k in ("illum", "lux", "light", "lum"))), None)
    return t, l, noms


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--phyphox", default="http://192.168.1.10:8080")
    a = ap.parse_args()
    url = a.phyphox.rstrip("/")
    t, l, noms = trouver_buffers(url)
    if not l:
        raise SystemExit(f"Pas de mesure de lumière trouvée. Ouvre l'expérience « Lumière » dans phyphox. Buffers : {noms}")
    print(f"Buffers phyphox : temps = {t}, lumière = {l}")
    requests.get(url + "/control?cmd=start", timeout=3)
    try:
        while True:
            b = requests.get(f"{url}/get?{l}", timeout=3).json()["buffer"][l]["buffer"]
            lux = next((v for v in reversed(b) if v is not None), None)
            mode, reglages = mode_lumiere(lux)
            print(f"\r  {lux if lux is not None else '?':>8} lux  ->  {mode:24s} {reglages}        ", end="", flush=True)
            time.sleep(1)
    except KeyboardInterrupt:
        requests.get(url + "/control?cmd=stop", timeout=3)
        print()


if __name__ == "__main__":
    main()
