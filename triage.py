"""TÂCHE 3 — VÉRIFICATION 15 s APRÈS UNE CHUTE (idée reprise du projet de l'équipe) + MICRO ÉTEINT PAR DÉFAUT.

Après une chute détectée :
  1. le boîtier demande : « M'entendez-vous ? Avez-vous mal ? Répondez oui ou non. »
  2. il ÉCOUTE 15 s (mots-clés seulement, rien n'est enregistré ni transcrit)
  3. il décide :
       réponse « oui / non / j'ai mal / aidez-moi »  -> CHUTE, PERSONNE QUI RÉPOND (urgence)
       silence                                       -> CHUTE SANS RÉPONSE (urgence vitale : tout le monde, priorité max)
  -> l'alerte téléphone ne dit plus seulement « chute », mais « chute ET la personne répond / ne répond pas ».

Micro ÉTEINT PAR DÉFAUT (plus respectueux de la vie privée que notre micro continu) :
  config.json -> "micro": "sur_evenement" (ouvert seulement après une chute ou une agitation forte) ou "continu".

Usage :
  python triage.py --simule silence        (sans micro : teste la logique ; aussi : oui, non, mal)
  python triage.py --direct                (vrai micro + vraie voix : il faut vosk + le modèle français)
  python triage.py --mmadl sub-10 fall run-01   (chute RÉELLE détectée par le radar mm-ADL -> vérification simulée)
"""
import argparse
import json
import os
import time

from alerte import envoyer
from contexte import charger_profil
from interaction import Voix, choisir_message

MOTS_REPONSE = ["oui", "non", "j'ai mal", "aidez-moi", "au secours"]
DELAI_S = 15


def ecouter(delai_s, modele_dir="models/vosk-fr"):
    """Écoute le micro jusqu'à `delai_s` secondes ; renvoie le premier mot-clé entendu, ou None (silence)."""
    import sounddevice as sd
    from vosk import Model
    from mots import assembler, recon, _mots
    r = recon(Model(modele_dir), 16000, MOTS_REPONSE)
    fin = time.time() + delai_s
    with sd.RawInputStream(samplerate=16000, blocksize=4000, dtype="int16", channels=1) as flux:
        while time.time() < fin:
            data, _ = flux.read(4000)
            if r.AcceptWaveform(bytes(data)):
                mots = assembler(_mots(r.Result()), MOTS_REPONSE)
                if mots:
                    return mots[0]["word"]
        mots = assembler(_mots(r.FinalResult()), MOTS_REPONSE)
    return mots[0]["word"] if mots else None


def decider(reponse):
    if reponse is None:
        return "CHUTE SANS RÉPONSE", "URGENCE VITALE possible : aucune réponse en 15 s"
    if reponse in ("j'ai mal", "aidez-moi", "au secours"):
        return "CHUTE, PERSONNE QUI RÉPOND", f"La personne répond : « {reponse} » -> douleur ou détresse"
    return "CHUTE, PERSONNE QUI RÉPOND", f"La personne répond : « {reponse} »"


def triage(profil, cfg, voix=None, reponse_simulee="__aucune__", delai_s=DELAI_S):
    _, texte_voix, texte_ecran = choisir_message(3, profil, cfg.get("langue", "fr"), chute=True)
    print(f"🔊 « {texte_voix or texte_ecran} »")
    if voix and texte_voix:
        voix.dire(texte_voix)
    print(f"🎙  micro ouvert {delai_s} s (mots-clés seulement, rien n'est enregistré)...")
    reponse = ecouter(delai_s) if reponse_simulee == "__aucune__" else reponse_simulee
    print("🎙  micro fermé")
    titre, detail = decider(reponse)
    texte = f"[{titre}] {profil.get('id', '')} {profil.get('lit', '') or ''}\n{detail}"
    contacts = profil.get("contacts") or []
    envoyer(texte, contacts, cfg.get("ntfy_topic", ""), niveau=3)
    return titre, reponse


def chute_mmadl(sujet, protocole, run):
    """Détecte une chute RÉELLE dans un enregistrement mm-ADL avec le modèle de posture (classif_posture.py)."""
    import joblib
    from classif_posture import fenetres_run
    from mmadl import RACINE, chemin
    mod = joblib.load(os.path.join("models", "posture_mmadl.joblib"))
    F = fenetres_run(chemin(sujet, protocole, run, RACINE)).fillna(0)
    p = mod["modele"].predict(F[mod["variables"]])
    for i in range(2, len(p)):
        if p[i] == p[i - 1] == p[i - 2] == "CHUTE":                   # 3 fenêtres de suite (1,5 s) : confirmé
            t = F.t.iloc[i] - F.t.iloc[0]
            vrai = F.classe.iloc[i]
            print(f"Chute détectée par le radar à t = {t:.1f} s (étiquette réelle à cet instant : {vrai})")
            return True
    print("Aucune chute détectée")
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--simule", choices=["silence", "oui", "non", "mal"])
    ap.add_argument("--direct", action="store_true")
    ap.add_argument("--mmadl", nargs=3, metavar=("SUJET", "PROTOCOLE", "RUN"))
    ap.add_argument("--mode", default=None)
    ap.add_argument("--patient", default=None)
    a = ap.parse_args()
    cfg = json.load(open("config.json", encoding="utf-8"))
    profil = charger_profil(cfg, a.mode, a.patient)
    print(f"Micro : mode « {cfg.get('micro', 'sur_evenement')} » (ouvert seulement après un événement)\n")
    if a.mmadl and not chute_mmadl(*a.mmadl):
        return
    if a.direct:
        triage(profil, cfg, Voix(True, cfg.get("langue", "fr")))
    else:
        rep = {"silence": None, "oui": "oui", "non": "non", "mal": "j'ai mal"}[a.simule or "silence"]
        triage(profil, cfg, reponse_simulee=rep)


if __name__ == "__main__":
    main()
