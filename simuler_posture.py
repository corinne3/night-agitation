"""POSTURE SIMULÉE (en attendant un vrai enregistrement) : on ajoute à une session réelle un flux
de posture calé sur ses phases, avec un bruit réaliste. Tout est marqué "simulee": true.

Usage : python simuler_posture.py data/session_20261204_011649
-> écrit posture_simulee.jsonl (utilisé automatiquement s'il n'y a pas de posture.jsonl réel)
"""
import json
import os
import sys

import numpy as np

POSTURE_PAR_PHASE = {"lever": "assis", "debout": "debout", "assis_retour": "assis", "sol": "sol"}
HAUTEUR = {"couche": 0.30, "assis": 0.62, "debout": 0.85, "sol": 0.12}


def simuler(dossier, periode=0.2, graine=0):
    rng = np.random.default_rng(graine)
    phases = [json.loads(l) for l in open(os.path.join(dossier, "phases.jsonl"), encoding="utf-8")]
    debuts = [p for p in phases if p["evenement"] == "debut"]
    fins = [p for p in phases if p["evenement"] == "fin"]
    n = 0
    with open(os.path.join(dossier, "posture_simulee.jsonl"), "w", encoding="utf-8") as f:
        for d, fi in zip(debuts, fins):
            nom = d["valeurs"]["phase"]
            vraie = POSTURE_PAR_PHASE.get(nom, "couche")
            t = d["ts"]
            while t < fi["ts"]:
                post, u = vraie, rng.random()
                # bruit réaliste : transitions, erreurs de reconnaissance, personne non détectée
                if nom == "pause" and t - d["ts"] < 5:
                    post = "assis"                                  # se rallonge
                elif nom == "agitation_forte" and u < 0.12:
                    post = "assis"                                  # se retourne : redressement bref
                elif u < 0.03:
                    post = "absent"
                elif u < 0.06:
                    post = rng.choice([p for p in HAUTEUR if p != vraie])
                v = {"simulee": True}
                if post != "absent":
                    v.update({"hauteur": round(HAUTEUR[post] + rng.normal(0, 0.03), 3),
                              "deplacement_lateral": round(abs(rng.normal(0.08 if post == "assis" else 0.02, 0.02)), 3)})
                f.write(json.dumps({"ts": round(t, 3), "source": "posture", "type": "mesure",
                                    "indice": v.get("hauteur"), "evenement": post, "niveau": None,
                                    "confiance": None, "valeurs": v}) + "\n")
                t += periode; n += 1
    print(f"posture_simulee.jsonl : {n} mesures (SIMULÉES, calées sur les phases réelles)")


if __name__ == "__main__":
    simuler(sys.argv[1])
