"""TÂCHE 2 bis — Mesurer le « GET UP & GO » avec le radar, à chaque lever (données réelles mm-ADL).

L'item Get Up & Go de Hendrich II est d'habitude un test fait UNE fois par un soignant.
Ici, le radar le mesure À CHAQUE LEVER, sans rien demander à la personne :
  début  = la carte de contrôle détecte la montée du mouvement (comme avance_lever.py)
  fin    = la hauteur du nuage (p90, lissée) atteint 85 % de la hauteur « debout » de la personne
  durée  = fin - début   (+ nombre de « tentatives » : retombées de hauteur avant d'être debout)

Validation : comparée à la durée ANNOTÉE (début « couché→assis » -> début « marche ») sur 11 personnes.
Les participants de mm-ADL sont des adultes en bonne santé : on mesure surtout la PRÉCISION de la mesure,
pas un risque. Les seuils durée -> score (0/1/3/4) sont ILLUSTRATIFS (hendrich.py).

Usage : python get_up_go.py
"""
import os

import numpy as np
import pandas as pd

from avance_lever import FEN, LAM, L, MARGE, episodes, fenetres
from hendrich import gug_depuis_duree
from mmadl import RACINE, images_radar, lister, segments


def analyser(dossier, sujet):
    segs = segments(dossier)
    w = fenetres(images_radar(dossier, segs))
    w["h"] = w.z_p90.rolling(3, min_periods=1).median()
    debout = w.h[w.label == "Walking"].median()                 # hauteur « debout » de la personne
    eps = episodes(segs)
    res = []
    for j, (a, b) in enumerate(eps):
        # fin annotée du lever : début du segment « marche » suivant
        apres = segs[(segs.debut > b) & (segs.Label == "Walking")]
        if apres.empty:
            continue
        fin_annot = apres.debut.iloc[0]
        if fin_annot - b > 20:
            continue
        autres = np.zeros(len(w), bool)
        for k, (a2, b2) in enumerate(eps):
            if k != j:
                m = MARGE * (b2 - a2)
                autres |= (w.t >= a2 + m) & (w.t < b2 - m)
        if autres.sum() < 6:
            continue
        le = np.log(w.energie[autres] + 0.5)
        med, mad = le.median(), max((le - le.median()).abs().median() * 1.4826, 0.1)
        lim = L * np.sqrt(LAM / (2 - LAM))
        zone = w[(w.t >= a + MARGE * (b - a)) & (w.t < fin_annot + 6)]
        ewma, t_debut, t_fin, tentatives, montee = 0.0, None, None, 0, False
        for _, r in zone.iterrows():
            z = min((np.log(r.energie + 0.5) - med) / mad, 3.0)
            ewma = LAM * z + (1 - LAM) * ewma
            if t_debut is None and ewma > lim:
                t_debut = r.t
            if t_debut is not None and t_fin is None and pd.notna(r.h):
                if r.h > 0.6 * debout and not montee:          # se redresse
                    montee = True; tentatives += 1
                elif r.h < 0.5 * debout and montee:            # retombe : nouvelle tentative
                    montee = False
                if r.h >= 0.85 * debout:
                    t_fin = r.t
        if t_debut is None or t_fin is None:
            continue
        res.append({"sujet": sujet, "duree_annotee_s": round(fin_annot - b, 2),
                    "duree_radar_s": round(t_fin - t_debut, 2), "tentatives": max(tentatives, 1)})
    return res


def main():
    tout = []
    for _, m in lister(protocole="lie").iterrows():
        tout += analyser(os.path.join(RACINE, m.release_path), m.subject_id)
    R = pd.DataFrame(tout)
    os.makedirs("resultats_mmadl", exist_ok=True)
    R.to_csv(os.path.join("resultats_mmadl", "get_up_go.csv"), index=False)
    ecart = R.duree_radar_s - R.duree_annotee_s
    print(f"{len(R)} levers mesurés, {R.sujet.nunique()} personnes")
    print(f"Durée annotée (couché→assis -> marche) : médiane {R.duree_annotee_s.median():.2f} s")
    print(f"Durée mesurée par le radar              : médiane {R.duree_radar_s.median():.2f} s")
    print(f"Écart radar - annotation : médiane {ecart.median():+.2f} s, écart absolu médian {ecart.abs().median():.2f} s, "
          f"corrélation {R.duree_radar_s.corr(R.duree_annotee_s):.2f}")
    print(f"Tentatives : {R.tentatives.value_counts().sort_index().to_dict()} (1 = lever d'un seul mouvement)")
    par = R.groupby("sujet").agg(levers=("duree_radar_s", "size"), duree_radar_med=("duree_radar_s", "median"),
                                 duree_annotee_med=("duree_annotee_s", "median"),
                                 plusieurs_tentatives=("tentatives", lambda s: (s > 1).mean())).round(2)
    par["GUG illustratif"] = par.duree_radar_med.map(gug_depuis_duree)
    print("\nPar personne :\n" + par.to_string())
    print("\nLecture : des adultes en bonne santé -> GUG attendu 0. L'intérêt est de MESURER chaque nuit, et de suivre"
          " une DÉGRADATION (lever plus long, plusieurs tentatives) chez une personne âgée.")


if __name__ == "__main__":
    main()
