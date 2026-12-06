"""ÉTAPE 4 (données réelles) — Classifieur de POSTURE sur le radar mm-ADL,
validé sur des PERSONNES JAMAIS VUES.

Classes (même regroupement que l'équipe, pour comparer) :
  COUCHE (LayBed-Stationary) · ASSIS (assis, assis→couché, debout→assis) · BORD_DU_LIT (couché→assis, assis→debout)
  DEBOUT (marche) · CHUTE (chute, au sol)

Variables : fenêtres glissantes de 1 s (pas de 0,5 s) sur les images radar ; pour chaque variable par image
(hauteurs p10/p50/p90, dispersion, nombre de points, vitesses, étendue), on prend moyenne / min / max,
plus la VARIATION de hauteur sur la fenêtre et sur 2 s (le mouvement vertical, clé du lever).

Deux validations (aucune personne ne sert à la fois à l'entraînement et au test) :
  1. COMME L'ÉQUIPE : entraînement sur sub-01..09, test sur sub-10 et sub-11
  2. PLUS EXIGEANT : « une personne de côté » x 11 (chaque personne est testée une fois, jamais vue)

Usage : python classif_posture.py                  (tous les protocoles ; 1er lancement : quelques minutes)
        python classif_posture.py --protocoles lie fall
"""
import argparse
import os
import time

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix, f1_score
from sklearn.utils.class_weight import compute_sample_weight

from mmadl import RACINE, images_radar, lister

CLASSES = ["COUCHE", "ASSIS", "BORD_DU_LIT", "DEBOUT", "CHUTE"]
VERS_CLASSE = {"LayBed-Stationary": "COUCHE", "Sit-Stationary": "ASSIS", "Transition-Sit-to-LayBed": "ASSIS",
               "Transition-Stand-to-Sit": "ASSIS", "Transition-LayBed-to-Sit": "BORD_DU_LIT",
               "Transition-Sit-to-Stand": "BORD_DU_LIT", "Walking": "DEBOUT", "Falling": "CHUTE",
               "LayFloor-Stationary": "CHUTE"}           # « sol→debout » : non utilisé (comme l'équipe)
VARS = ["n_points", "v_moy", "energie", "v_p90", "z_p90", "z_p50", "z_p10", "z_std", "xy_etendue", "n_cibles"]
CACHE = os.path.join("resultats_mmadl", "cache_fenetres_v2")
GROUPES = {   # pour l'étude d'ablation : on retire un groupe de variables à la fois
    "variation de hauteur (dz)": lambda c: c.startswith("dz_"),
    "hauteurs (z)": lambda c: c.startswith("z_"),
    "vitesses (v, énergie)": lambda c: c.startswith(("v_", "energie")),
    "nombre de points / cibles": lambda c: c.startswith(("n_points", "n_cibles")),
    "étendue horizontale": lambda c: c.startswith("xy_"),
}
FEN, PAS = 1.0, 0.5


def fenetres_run(dossier):
    df = images_radar(dossier).sort_values("t").reset_index(drop=True)
    df["classe"] = df.label.map(VERS_CLASSE)
    t0, t1 = df.t.min(), df.t.max()
    lignes = []
    tt = df.t.values
    for debut in np.arange(t0, t1 - FEN, PAS):
        i, j = np.searchsorted(tt, [debut, debut + FEN])           # rapide : les images sont triées par temps
        w = df.iloc[i:j]
        if len(w) < 5:
            continue
        cl = w.classe.dropna()
        if len(cl) < 0.6 * len(w):                       # fenêtre trop peu étiquetée
            continue
        maj = cl.value_counts()
        f = {"t": debut, "classe": maj.index[0],               # classe majoritaire
             "purete": maj.iloc[0] / len(cl),                  # < 0,6 : fenêtre à cheval sur 2 classes
             "classe_fin": cl.iloc[-1]}                        # classe à la fin de la fenêtre (temps réel)
        for v in VARS:
            s = w[v]
            f[f"{v}_moy"], f[f"{v}_min"], f[f"{v}_max"] = s.mean(), s.min(), s.max()
        f["dz_p90_1s"] = w.z_p90.iloc[-3:].mean() - w.z_p90.iloc[:3].mean()
        k = np.searchsorted(tt, debut - 1)
        avant = df.iloc[k:i]
        f["dz_p90_2s"] = w.z_p90.iloc[-3:].mean() - (avant.z_p90.mean() if len(avant) else w.z_p90.iloc[0])
        lignes.append(f)
    return pd.DataFrame(lignes)


def charger(protocoles):
    os.makedirs(CACHE, exist_ok=True)
    tout = []
    man = lister()
    man = man[man.collection_protocol.isin(protocoles)]
    for _, m in man.iterrows():
        c = os.path.join(CACHE, f"{m.recording_id}.csv")
        if os.path.exists(c):
            f = pd.read_csv(c)
        else:
            t = time.time()
            f = fenetres_run(os.path.join(RACINE, m.release_path))
            f.to_csv(c, index=False)
            print(f"  {m.recording_id} : {len(f)} fenêtres ({time.time() - t:.0f} s)")
        f["sujet"], f["protocole"] = m.subject_id, m.collection_protocol
        tout.append(f)
    return pd.concat(tout, ignore_index=True)


def modele():
    return HistGradientBoostingClassifier(max_iter=300, learning_rate=0.08, max_leaf_nodes=31, random_state=0)


def une_personne_de_cote(D, cols, cible="classe"):
    """Validation « une personne de côté » : renvoie les prédictions et les scores par personne."""
    pred, res = pd.Series(index=D.index, dtype=object), []
    for s in sorted(D.sujet.unique()):
        te = D.sujet == s
        m = modele().fit(D.loc[~te, cols], D.loc[~te, cible],
                         sample_weight=compute_sample_weight("balanced", D.loc[~te, cible]))
        p = m.predict(D.loc[te, cols]); pred[te] = p
        y = D.loc[te, cible].values
        res.append({"sujet": s, "fenêtres": int(te.sum()), "exactitude": accuracy_score(y, p),
                    "F1 macro": f1_score(y, p, labels=CLASSES, average="macro", zero_division=0),
                    "rappel BORD_DU_LIT": (p[y == "BORD_DU_LIT"] == "BORD_DU_LIT").mean() if (y == "BORD_DU_LIT").any() else np.nan,
                    "précision BORD_DU_LIT": (y[p == "BORD_DU_LIT"] == "BORD_DU_LIT").mean() if (p == "BORD_DU_LIT").any() else np.nan})
    return pred, pd.DataFrame(res).set_index("sujet")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--protocoles", nargs="*", default=["walk", "sit", "lie", "fall"])
    ap.add_argument("--toutes-fenetres", action="store_true",
                    help="garde les fenêtres à cheval sur 2 postures ; étiquette = posture à la FIN de la fenêtre "
                         "(comme en temps réel) -> comparaison juste avec l'équipe")
    ap.add_argument("--ablation", action="store_true", help="importance des groupes de variables (retrait un à un)")
    a = ap.parse_args()
    D = charger(a.protocoles).dropna(subset=["classe"])
    if a.toutes_fenetres:
        D["classe"] = D["classe_fin"]
        print("MODE TOUTES FENÊTRES : étiquette = posture à la fin de la fenêtre, aucune fenêtre écartée")
    else:
        n0 = len(D); D = D[D.purete >= 0.6]
        print(f"MODE FENÊTRES PURES : {n0 - len(D)} fenêtres à cheval sur 2 postures écartées ({(n0 - len(D)) / n0:.0%})")
    D = D.sort_values(["sujet", "protocole", "t"]).reset_index(drop=True)
    X_cols = [c for c in D.columns if c not in ("t", "classe", "sujet", "protocole", "purete", "classe_fin")]
    D[X_cols] = D[X_cols].fillna(0)
    print(f"\n{len(D)} fenêtres de 1 s, {D.sujet.nunique()} personnes, protocoles {a.protocoles}")
    print("Répartition :", D.classe.value_counts().to_dict())

    # -------- 1. comme l'équipe : test sur sub-10 et sub-11
    test = D.sujet.isin(["sub-10", "sub-11"])
    if test.any() and (~test).any():
        m = modele().fit(D.loc[~test, X_cols], D.loc[~test, "classe"],
                         sample_weight=compute_sample_weight("balanced", D.loc[~test, "classe"]))
        p = m.predict(D.loc[test, X_cols])
        print("\n=== 1. Entraînement sub-01..09, test sur sub-10 + sub-11 (jamais vus) ===")
        print(classification_report(D.loc[test, "classe"], p, labels=CLASSES, zero_division=0, digits=3))
        cm = pd.DataFrame(confusion_matrix(D.loc[test, "classe"], p, labels=CLASSES),
                          index=[f"vrai {c}" for c in CLASSES], columns=[c[:6] for c in CLASSES])
        print(cm.to_string())
        print("  (équipe, même découpage, image par image + lissage 0,6 s : exactitude 75,8 %, F1 pondéré 0,770)")

    # -------- 2. une personne de côté, 11 fois
    print("\n=== 2. Une personne de côté (chaque personne testée une fois, jamais vue) ===")
    pred_tout, R = une_personne_de_cote(D, X_cols)
    print(R.round(3).to_string())
    print(f"\nMoyenne sur {len(R)} personnes : exactitude {R.exactitude.mean():.1%} ± {R.exactitude.std():.1%}  |  "
          f"F1 macro {R['F1 macro'].mean():.3f} ± {R['F1 macro'].std():.3f}  |  "
          f"BORD_DU_LIT : rappel {R['rappel BORD_DU_LIT'].mean():.1%}, précision {R['précision BORD_DU_LIT'].mean():.1%}")
    print("\nToutes personnes confondues :")
    print(classification_report(D.classe, pred_tout, labels=CLASSES, zero_division=0, digits=3))

    # -------- modèle final + coût de calcul
    m = modele().fit(D[X_cols], D.classe, sample_weight=compute_sample_weight("balanced", D.classe))
    os.makedirs("models", exist_ok=True)
    chemin = os.path.join("models", "posture_mmadl.joblib")
    joblib.dump({"modele": m, "variables": X_cols, "classes": CLASSES}, chemin)
    t = time.time(); m.predict(D[X_cols].iloc[:2000]); dt = (time.time() - t) / 2000 * 1000
    print(f"Modèle final : {chemin}  ({os.path.getsize(chemin) / 1024:.0f} Ko, {dt:.3f} ms par fenêtre sur ce CPU)")
    R.to_csv(os.path.join("resultats_mmadl", "classif_par_personne" + ("_toutes" if a.toutes_fenetres else "") + ".csv"))

    if a.ablation:
        print("\n=== 3. ABLATION : que perd-on en retirant chaque groupe de variables ? (une personne de côté) ===")
        ref = R["F1 macro"].mean()
        lignes = [{"variables retirées": "(aucune : référence)", "nb variables": len(X_cols),
                   "F1 macro": round(ref, 3), "écart": 0.0,
                   "rappel BORD_DU_LIT": round(R["rappel BORD_DU_LIT"].mean(), 3)}]
        for nom, f in GROUPES.items():
            cols = [c for c in X_cols if not f(c)]
            _, Rg = une_personne_de_cote(D, cols)
            lignes.append({"variables retirées": nom, "nb variables": len(cols),
                           "F1 macro": round(Rg["F1 macro"].mean(), 3),
                           "écart": round(Rg["F1 macro"].mean() - ref, 3),
                           "rappel BORD_DU_LIT": round(Rg["rappel BORD_DU_LIT"].mean(), 3)})
            print(f"  sans {nom} : F1 macro {Rg['F1 macro'].mean():.3f} ({Rg['F1 macro'].mean() - ref:+.3f})")
        A = pd.DataFrame(lignes)
        print("\n" + A.to_string(index=False))
        A.to_csv(os.path.join("resultats_mmadl", "ablation.csv"), index=False)
        print("  Lecture : plus l'écart est négatif, plus le groupe retiré était utile.")
    print("Variables :", len(X_cols))


if __name__ == "__main__":
    main()
