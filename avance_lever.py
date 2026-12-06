"""ÉTAPE 2 (données réelles) — Le MOUVEMENT précède-t-il le CHANGEMENT DE POSTURE ?

Sur mm-ADL (protocole « lie » : se coucher, rester couché quelques secondes, se relever),
pour chaque épisode « couché -> couché→assis », on compare deux détecteurs :

  A. MOUVEMENT (notre approche) : énergie de mouvement radar (somme des |v|) par fenêtre de 0,5 s,
     comparée à la RÉFÉRENCE DE LA PERSONNE (ses autres périodes couchées : médiane + MAD, en log),
     surveillée par une carte de contrôle EWMA (λ = 0,3, limite L = 3).
  B. POSTURE (l'approche « modèle de posture ») : la hauteur du nuage (p90) dépasse la hauteur
     couchée de la personne de plus de 0,25 m pendant 0,5 s.

Mesure : instant de détection par rapport au DÉBUT ANNOTÉ de « couché→assis » (négatif = avant).
Fausse alerte : détection plus de 2 s avant ce début (la personne est encore censée être couchée immobile).

Référence de la personne : épisodes de la MÊME personne, en excluant l'épisode testé (pas de fuite).

Usage : python avance_lever.py                 (tous les enregistrements « lie » présents)
        python avance_lever.py --sujets sub-01 sub-02
"""
import argparse
import os

import numpy as np
import pandas as pd

from mmadl import RACINE, images_radar, lister, segments

FEN = 0.5          # s : taille d'une fenêtre d'analyse
LAM, L = 0.3, 3.0
DELTA_H = 0.25     # m
MARGE = 0.25       # part de la période couchée retirée au début et à la fin (transitions)
COURT = 1.5        # s : épisode « très court », compté à part


def fenetres(df):
    """Agrège les images radar par fenêtres de 0,5 s."""
    k = ((df.t - df.t.min()) // FEN).astype(int)
    g = df.groupby(k)
    w = pd.DataFrame({"t": g.t.first(), "energie": g.energie.mean(), "z_p90": g.z_p90.median(),
                      "label": g.label.agg(lambda s: s.dropna().iloc[0] if s.notna().any() else None)})
    return w.reset_index(drop=True)


def episodes(segs):
    """Liste des (début couché, début couché→assis) consécutifs."""
    ep = []
    for i in range(len(segs) - 1):
        if segs.Label[i] == "LayBed-Stationary" and segs.Label[i + 1] == "Transition-LayBed-to-Sit":
            ep.append((segs.debut[i], segs.debut[i + 1]))
    return ep


def analyser_run(dossier, sujet):
    segs = segments(dossier)
    w = fenetres(images_radar(dossier, segs))
    eps = episodes(segs)
    res = []
    for j, (a, b) in enumerate(eps):
        # référence : les AUTRES épisodes couchés de la personne (on retire 1 s au début et à la fin)
        autres = np.zeros(len(w), bool)
        for k, (a2, b2) in enumerate(eps):
            if k != j:
                m = MARGE * (b2 - a2)                                # marge adaptée à la durée couchée
                autres |= (w.t >= a2 + m) & (w.t < b2 - m)
        if autres.sum() < 6:
            continue
        le = np.log(w.energie[autres] + 0.5)
        med, mad = le.median(), max((le - le.median()).abs().median() * 1.4826, 0.1)
        h_couche = w.z_p90[autres].median()
        lim = L * np.sqrt(LAM / (2 - LAM))
        zone = w[(w.t >= a + MARGE * (b - a)) & (w.t < b + 4)]       # du début (marge) à 4 s après
        ewma, det_mvt, det_post, n_haut = 0.0, None, None, 0
        for _, r in zone.iterrows():
            z = min((np.log(r.energie + 0.5) - med) / mad, 3.0)       # écrêté : il faut une dérive durable
            ewma = LAM * z + (1 - LAM) * ewma
            if det_mvt is None and ewma > lim:
                det_mvt = r.t - b
            n_haut = n_haut + 1 if (pd.notna(r.z_p90) and r.z_p90 > h_couche + DELTA_H) else 0
            if det_post is None and n_haut >= 1 / FEN * 0.5 + 0.5:      # 0,5 s au-dessus
                det_post = r.t - b
        res.append({"sujet": sujet, "duree_couche_s": round(b - a, 1), "tres_court": (b - a) < COURT,
                    "bruit_reference": round(mad, 2), "det_mouvement_s": det_mvt, "det_posture_s": det_post})
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sujets", nargs="*")
    a = ap.parse_args()
    man = lister(protocole="lie")
    if a.sujets:
        man = man[man.subject_id.isin(a.sujets)]
    tout = []
    for _, m in man.iterrows():
        r = analyser_run(os.path.join(RACINE, m.release_path), m.subject_id)
        print(f"  {m.recording_id} : {len(r)} épisodes")
        tout += r
    R = pd.DataFrame(tout)
    os.makedirs("resultats_mmadl", exist_ok=True)
    R.to_csv(os.path.join("resultats_mmadl", "avance_lever.csv"), index=False)

    def bilan(col, R=R):
        d = R[col]
        ok = d.notna()
        return {"détecté": f"{ok.mean():.0%}",
                "médiane (s)": round(d.median(), 2),
                "avant le début annoté": f"{(d < 0).mean():.0%}",
                "fausse alerte (> 2 s avant)": f"{(d < -2).mean():.0%}",
                "plus de 1 s après": f"{(d > 1).mean():.0%}"}
    print(f"\n=== {len(R)} épisodes « couché -> couché→assis », {R.sujet.nunique()} personne(s) ===")
    print(f"Durée couchée : médiane {R.duree_couche_s.median():.1f} s")
    T = pd.DataFrame({"A. MOUVEMENT (EWMA, référence perso)": bilan("det_mouvement_s"),
                      "B. POSTURE (hauteur +0,25 m)": bilan("det_posture_s")})
    print(T.to_string())
    normaux = R[~R.tres_court]
    print(f"\nSans les épisodes très courts (couché < {COURT} s, {int(R.tres_court.sum())} épisodes retirés) :")
    print(pd.DataFrame({"A. MOUVEMENT": bilan("det_mouvement_s", normaux),
                        "B. POSTURE": bilan("det_posture_s", normaux)}).to_string())
    both = R.dropna(subset=["det_mouvement_s", "det_posture_s"])
    gain = both.det_posture_s - both.det_mouvement_s
    print(f"\nAvance du mouvement sur la posture : médiane {gain.median():+.2f} s "
          f"(le mouvement détecte en premier dans {(gain > 0).mean():.0%} des épisodes)")
    if R.sujet.nunique() > 1:
        par = R.groupby("sujet").apply(lambda d: pd.Series({
            "épisodes": len(d), "couché médian (s)": d.duree_couche_s.median(),
            "bruit référence": d.bruit_reference.median(),
            "mvt médiane (s)": d.det_mouvement_s.median(),
            "posture médiane (s)": d.det_posture_s.median(),
            "mvt en 1er": (d.det_mouvement_s < d.det_posture_s).mean()}), include_groups=False).round(2)
        print("\nPar personne :\n" + par.to_string())
    print("\nRésultats : resultats_mmadl/avance_lever.csv")


if __name__ == "__main__":
    main()
