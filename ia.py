"""Les briques d'IA apprises, sur les indices des 3 capteurs.

1. Détection d'anomalies MULTIVARIÉE (Isolation Forest), apprise sur les périodes calmes
   de la personne : « ce mélange de signaux ne ressemble pas à ses nuits calmes ».
   (le screening multivarié, appliqué au sommeil)
2. Classifieur supervisé (forêt aléatoire) : calme / agitation légère / forte / lever / parole,
   validé par BLOCS DE TEMPS (pas de mélange aléatoire, sinon le score est trop beau).
3. Export ESP32 : un arbre de décision de profondeur 4, traduit en fonction C (quelques Ko).
   Version Raspberry Pi : la forêt complète, plus les variables de posture si disponibles.

Usage : python ia.py data/session_20261204_011649 [--periode 2.5]
"""
import argparse
import json
import os

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest, RandomForestClassifier
from sklearn.metrics import classification_report, confusion_matrix, roc_auc_score
from sklearn.model_selection import GroupKFold
from sklearn.tree import DecisionTreeClassifier, _tree

from detection import z_robuste
from indices import indices_session

CLASSES = ["calme", "legere", "forte", "lever", "parole", "sol"]


def etiquette(phase):
    p = str(phase)
    if p in ("calme", "silence", "silence_fin"):
        return "calme"
    if p == "agitation_legere":
        return "legere"
    if p == "agitation_forte":
        return "forte"
    if p in ("lever", "assis_retour", "debout"):
        return "lever"
    if p in ("calme_retour",):
        return "calme"
    if p == "sol":
        return "sol"
    if p == "releve":
        return "lever"
    if p.startswith(("parole", "mot:", "phrases", "toux")):
        return "parole"
    return None  # « pause » (se rallonge) : ambigu, exclu de l'apprentissage


def variables(df, phase1_s=60):
    """Variables par période : écarts à la référence de la personne + contexte temporel."""
    ref = df.t < phase1_s
    X = pd.DataFrame(index=df.index)
    for c in ("accel", "radar"):
        if c in df:
            X[f"z_{c}"], _, _ = z_robuste(df[c], df.loc[ref, c])
    if "micro_db_max" in df:
        X["micro_max_vs_ref"] = df.micro_db_max - np.nanmedian(df.loc[ref, "micro_db_max"])
        X["micro_moy_vs_ref"] = df.micro_db - np.nanmedian(df.loc[ref, "micro_db"])
        X["micro_medium"] = df.micro_medium
    for c in [c for c in X.columns if c.startswith("z_")]:
        X[f"{c}_moy3"] = X[c].rolling(3, min_periods=1).mean()     # tendance récente
        X[f"{c}_max3"] = X[c].rolling(3, min_periods=1).max()
    for c in ("posture_assis", "posture_debout", "posture_sol", "hauteur", "bord"):   # mode « nuage de points »
        if c in df:
            X[c] = df[c]
    return X.fillna(0)


def anomalies(X, df, phase1_s=60):
    ref = df.t < phase1_s
    cols = [c for c in X.columns if not c.endswith(("_moy3", "_max3"))
            and not c.startswith(("posture_", "hauteur", "bord"))]   # anomalies : signaux continus seulement
    iso = IsolationForest(n_estimators=200, random_state=0).fit(X.loc[ref, cols])
    score = -iso.score_samples(X[cols])                      # plus haut = plus anormal
    seuil = np.quantile(-iso.score_samples(X.loc[ref, cols]), 0.99)
    return pd.Series(score, index=X.index), seuil


def arbre_vers_c(arbre, noms, classes, nom_fn="classer_periode"):
    """Traduit un arbre sklearn en fonction C : ce qui tournerait sur l'ESP32."""
    t = arbre.tree_
    lignes = [f"// Généré automatiquement par ia.py — {len(noms)} variables, profondeur {arbre.get_depth()}",
              f"// classes : " + ", ".join(f"{i}={c}" for i, c in enumerate(classes)),
              f"int {nom_fn}(const float *x) {{"]

    def rec(n, ind):
        if t.feature[n] == _tree.TREE_UNDEFINED:
            lignes.append(f"{ind}return {int(np.argmax(t.value[n]))};  // {classes[int(np.argmax(t.value[n]))]}")
            return
        lignes.append(f"{ind}if (x[{t.feature[n]}] <= {t.threshold[n]:.4f}f) {{  // {noms[t.feature[n]]}")
        rec(t.children_left[n], ind + "  ")
        lignes.append(f"{ind}}} else {{")
        rec(t.children_right[n], ind + "  ")
        lignes.append(f"{ind}}}")
    rec(0, "  ")
    lignes.append("}")
    return "\n".join(lignes)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dossier")
    ap.add_argument("--periode", type=float, default=2.5)
    ap.add_argument("--sans-posture", action="store_true", help="compare : sans les variables de posture")
    a = ap.parse_args()
    cfg = json.load(open("config.json", encoding="utf-8"))
    df, phases, t0 = indices_session(a.dossier, a.periode,
                                     {"accel": True, "radar": True, "micro": True, "posture": not a.sans_posture})
    X = variables(df, cfg["phase1_s"])
    if df.attrs.get("posture_simulee"):
        print("⚠ Les variables de posture sont SIMULÉES (posture_simulee.jsonl).")
    print(f"Variables utilisées : {list(X.columns)}\n")
    y = df.phase.map(etiquette)

    # ---------------- 1. anomalies multivariées
    score, seuil = anomalies(X, df, cfg["phase1_s"])
    df["anomalie"] = score
    eval_ = y.isin(["calme", "legere"]) & (df.t >= cfg["phase1_s"])
    auc = roc_auc_score((y[eval_] == "legere").astype(int), score[eval_])
    t_leg = next(d - t0 for d, f, n in phases if n == "agitation_legere")
    t_lev = next(d - t0 for d, f, n in phases if n == "lever")
    hors = df[(score > seuil) & (df.t >= t_leg - a.periode)]
    calme_apres = (score > seuil)[(y == "calme") & (df.t >= cfg["phase1_s"])]
    print("=== 1. DÉTECTION D'ANOMALIES MULTIVARIÉE (Isolation Forest, apprise sur 60 s calmes) ===")
    print(f"  AUC agitation légère vs calme : {auc:.2f}  (1 = séparation parfaite, 0,5 = hasard)")
    if len(hors):
        print(f"  1re anomalie {hors.t.iloc[0] - t_leg:.1f} s après le début de l'agitation légère "
              f"-> {t_lev - hors.t.iloc[0]:.0f} s avant le lever")
    print(f"  Périodes calmes signalées à tort : {int(calme_apres.sum())}/{len(calme_apres)}")

    # ---------------- 2. classifieur, validation par blocs de 30 s
    m = y.notna()
    Xm, ym = X[m], y[m]
    groupes = (df.t[m] // 30).astype(int)
    pred = pd.Series(index=ym.index, dtype=object)
    for tr, te in GroupKFold(n_splits=5).split(Xm, ym, groupes):
        rf = RandomForestClassifier(n_estimators=200, min_samples_leaf=2, random_state=0,
                                    class_weight="balanced").fit(Xm.iloc[tr], ym.iloc[tr])
        pred.iloc[te] = rf.predict(Xm.iloc[te])
    print("\n=== 2. CLASSIFIEUR (forêt aléatoire, validation par blocs de 30 s) ===")
    print(classification_report(ym, pred, labels=CLASSES, zero_division=0, digits=2))
    cm = pd.DataFrame(confusion_matrix(ym, pred, labels=CLASSES), index=[f"vrai {c}" for c in CLASSES],
                      columns=[f"prédit {c}" for c in CLASSES])
    print(cm.to_string())
    rf = RandomForestClassifier(n_estimators=200, min_samples_leaf=2, random_state=0,
                                class_weight="balanced").fit(Xm, ym)
    imp = pd.Series(rf.feature_importances_, index=X.columns).sort_values(ascending=False)
    print("\n  Variables les plus utiles :", ", ".join(f"{k} {v:.2f}" for k, v in imp.head(5).items()))

    # ---------------- 3. version ESP32 : un petit arbre exporté en C
    arbre = DecisionTreeClassifier(max_depth=4, min_samples_leaf=3, class_weight="balanced",
                                   random_state=0)
    pred_a = pd.Series(index=ym.index, dtype=object)
    for tr, te in GroupKFold(n_splits=5).split(Xm, ym, groupes):
        pred_a.iloc[te] = arbre.fit(Xm.iloc[tr], ym.iloc[tr]).predict(Xm.iloc[te])
    arbre.fit(Xm, ym)
    acc_rf, acc_a = (pred == ym).mean(), (pred_a == ym).mean()
    code = arbre_vers_c(arbre, list(X.columns), list(arbre.classes_))
    with open(os.path.join(a.dossier, "classifieur_esp32.c"), "w", encoding="utf-8") as f:
        f.write(code + "\n")
    print("\n=== 3. ESP32 vs RASPBERRY PI ===")
    print(f"  Forêt aléatoire (Raspberry Pi, 200 arbres) : exactitude {acc_rf:.0%}")
    print(f"  Arbre profondeur 4 (ESP32, ~{code.count('if (')} tests) : exactitude {acc_a:.0%}  "
          f"-> code C : classifieur_esp32.c")

    df["classe_predite"] = None
    df.loc[ym.index, "classe_predite"] = pred
    df[["t", "phase", "anomalie", "classe_predite"]].to_csv(os.path.join(a.dossier, "ia_resultats.csv"), index=False)
    print(f"\n  Limites : 1 personne, 1 session de 10 min ({len(ym)} périodes) -> résultats indicatifs.")


if __name__ == "__main__":
    main()
