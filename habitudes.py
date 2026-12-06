"""PRÉDIRE PLUS TÔT : apprendre les HEURES DE LEVER habituelles de la personne (horizon : des dizaines de minutes).

Réponse à la remarque de l'équipe (« 2 s, on ne peut rien en faire ») — 3 horizons :
  heures   -> habitudes (ce fichier) : prévenir AVANT l'heure habituelle de lever
  minutes  -> agitation qui monte (cartes de contrôle, fusion.py)
  secondes -> bord du lit / lever : seul le boîtier agit (voix, veilleuse)

Principe :
- le système ne garde QUE les heures de lever des nuits passées (pas de son, pas d'image) ;
- sur les 28 dernières nuits, il calcule pour chaque tranche de 10 min la part des nuits avec un lever à ± 15 min ;
- tranche à >= 25 % -> « créneau habituel » ; pré-alerte 15 min avant le début du créneau
  (domicile : rappel à l'aidant ; HAD / hôpital : passage ou toilettes accompagnées planifiés)
  + sensibilité renforcée pendant le créneau ;
- apprentissage EN LIGNE : la nuit k n'utilise que les nuits 0..k-1 (aucune triche), au moins 5 nuits d'historique.

TOUT EST SIMULÉ : une personne fictive (lever ~ 3 h ± 20 min, 3 nuits sur 4 ; 30 % des levers BRUSQUES, sans
agitation avant), des nuits construites à partir des niveaux réels de ta session (simulateur.py).
Ce test montre le MÉCANISME ; les vraies habitudes viendront de vraies nuits.

Usage :
  python habitudes.py data/session_20261204_011649 [--nuits 80] [--graine 0]     (réglage par défaut, nuit par nuit)
  python habitudes.py data/session_... --sensibilite                             (12 réglages x 3 graines : quel compromis ?)
  python habitudes.py data/session_... --derive                                  (l'habitude avance de 30 min en 3 semaines)
"""
import argparse
import json
import os

import numpy as np
import pandas as pd

from fusion import analyser
from indices import indices_session
from simulateur import banque, nuit

DEBUT_NUIT_H = 23            # la nuit simulée commence à 23 h
DUREE_S = 8 * 3600
TRANCHE_S, PREAVIS_S, MIN_NUITS = 600, 900, 5
REGLAGE = {"seuil": 0.25, "voisinage_min": 15, "historique_nuits": 28}     # choisi par --sensibilite
COL_TOUS = "tous levers prévenus par l'habitude >=5 min"
HORIZON_UTILE_S = 3600       # une pré-alerte plus d'1 h avant le lever ne compte pas comme une avance
DERIVE = (30, 21, 30)        # --derive : à partir de la nuit 30, le lever avance de 30 min en 21 nuits


def heure(t_s):
    h = (DEBUT_NUIT_H + t_s / 3600) % 24
    return f"{int(h):02d}:{int(round(h % 1 * 60)) % 60:02d}"


def creneaux(levers_passes, n_nuits, seuil, voisinage_s, duree_s=DUREE_S):
    """Créneaux habituels [(début, fin)] appris sur les nuits passées. levers_passes : heures de lever (s)."""
    if n_nuits < MIN_NUITS or not levers_passes:
        return []
    bords = np.arange(0, duree_s, TRANCHE_S)
    lv = np.array(levers_passes)
    p = np.array([(np.abs(lv - (b + TRANCHE_S / 2)) <= voisinage_s).sum() / n_nuits for b in bords])
    res, debut = [], None
    for b, pi in zip(bords, p):
        if pi >= seuil and debut is None:
            debut = b
        if pi < seuil and debut is not None:
            res.append((debut, b)); debut = None
    if debut is not None:
        res.append((debut, duree_s))
    return res


def simuler_nuits(b, cfg, n, graine, derive=False):
    """Simule les nuits UNE fois (lever, brusque, avance donnée par l'agitation) : indépendant du réglage des habitudes."""
    rng = np.random.default_rng(graine)
    per = cfg["periode_s"]
    cfg_n = dict(cfg); cfg_n["phase1_s"] = 3600
    nuits = []
    for k in range(n):
        leve = rng.random() < 0.75
        brusque = bool(leve and rng.random() < 0.30)
        t_lever, av_agit = None, None
        if leve:
            decalage = 0.0
            if derive:
                debut, duree, minutes = DERIVE
                decalage = -minutes * 60 * float(np.clip((k - debut) / duree, 0, 1))
            t_cible = 4 * 3600 + decalage + rng.normal(0, 20 * 60)            # vers 3 h du matin
            i = int(np.clip(t_cible / per, 400, DUREE_S / per - 400))
            d, t_lever = nuit(b, rng, per, scenario="lever", i_lever=i, brusque=brusque)
        else:
            d, _ = nuit(b, rng, per, scenario="calme")
        out = analyser(d, cfg_n)
        if t_lever:
            alertes = out[(out.niveau >= 1) & (out.t >= t_lever - 1800) & (out.t <= t_lever + 60)]
            av_agit = max(t_lever - alertes.t.iloc[0], 0) if len(alertes) else 0
        nuits.append({"t_lever": t_lever, "brusque": brusque if leve else None, "av_agit": av_agit})
    return nuits


def evaluer(nuits, seuil, voisinage_min, historique_nuits):
    """Apprentissage EN LIGNE des habitudes : la nuit k n'utilise que les nuits précédentes."""
    historique, lignes = [], []
    for k, nt in enumerate(nuits):
        passe = historique[-historique_nuits:]
        cr = creneaux([x for x in passe if x is not None], len(passe), seuil, voisinage_min * 60)
        prealertes = [max(d - PREAVIS_S, 0) for d, _ in cr]
        t_lever = nt["t_lever"]
        etat = ("(apprentissage)" if len(historique) < MIN_NUITS else "aucun créneau net") if not cr else \
            ", ".join(f"{heure(x)}-{heure(y)}" for x, y in cr)
        r = {"nuit": k + 1, "lever": heure(t_lever) if t_lever else "—", "brusque": nt["brusque"], "créneaux appris": etat}
        if t_lever:
            utiles = [p for p in prealertes if 0 <= t_lever - p <= HORIZON_UTILE_S]
            av_hab = t_lever - min(utiles) if utiles else 0
            r.update({"avance agitation (min)": round(nt["av_agit"] / 60, 1), "avance habitude (min)": round(av_hab / 60, 1),
                      "avance combinée (min)": round(max(nt["av_agit"], av_hab) / 60, 1)})
        r["pré-alertes inutiles"] = sum(1 for p in prealertes if not (t_lever and 0 <= t_lever - p <= HORIZON_UTILE_S))
        r["apres_apprentissage"] = len(historique) >= MIN_NUITS
        lignes.append(r)
        historique.append(t_lever)
    return pd.DataFrame(lignes)


def bilan(R):
    """Mesures sur les nuits après les 5 premières (le système a eu le temps d'apprendre)."""
    A = R[R.apres_apprentissage]
    L = A[A.lever != "—"]
    S, G = L[L.brusque == True], L[L.brusque == False]
    return {"brusques prévenus >=5 min": (S["avance combinée (min)"] >= 5).mean() if len(S) else np.nan,
            "avance médiane brusques (min)": S["avance combinée (min)"].median() if len(S) else np.nan,
            COL_TOUS: (L["avance habitude (min)"] >= 5).mean(),
            "pré-alertes inutiles / nuit": A["pré-alertes inutiles"].sum() / len(A),
            "nuits sans créneau (après 5 nuits)": (A["créneaux appris"] == "aucun créneau net").mean(),
            "n brusques": len(S)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dossier")
    ap.add_argument("--nuits", type=int, default=80)
    ap.add_argument("--graine", type=int, default=0)
    ap.add_argument("--sensibilite", action="store_true", help="12 réglages x 3 graines")
    ap.add_argument("--derive", action="store_true", help="l'heure de lever avance de 30 min en 3 semaines")
    ap.add_argument("--seuil", type=float, default=REGLAGE["seuil"])
    ap.add_argument("--voisinage", type=int, default=REGLAGE["voisinage_min"], help="minutes")
    ap.add_argument("--historique", type=int, default=REGLAGE["historique_nuits"], help="nuits")
    a = ap.parse_args()
    cfg = json.load(open("config.json", encoding="utf-8"))
    df, _, _ = indices_session(a.dossier, cfg["periode_s"], {k: True for k in ("accel", "radar", "micro", "posture")})
    b = banque(df)
    pd.set_option("display.width", 220)
    os.makedirs("resultats", exist_ok=True)
    print("⚠ TOUT EST SIMULÉ : personne fictive (lever vers 3 h ± 20 min, 3 nuits sur 4, 30 % de levers brusques)"
          + (" ; l'habitude DÉRIVE : -30 min entre la nuit 30 et la nuit 51" if a.derive else "") + "\n")

    if a.sensibilite:
        graines = [0, 1, 2]
        lot = {g: simuler_nuits(b, cfg, a.nuits, g, a.derive) for g in graines}
        print(f"Nuits simulées : {a.nuits} x {len(graines)} graines (mêmes nuits pour tous les réglages)\n")
        lignes = []
        for seuil in (0.20, 0.25, 0.30):
            for vois in (15, 30):
                for histo in (14, 28):
                    m = pd.DataFrame([bilan(evaluer(lot[g], seuil, vois, histo)) for g in graines])
                    lignes.append({"seuil": f"{seuil:.0%}", "voisinage": f"± {vois} min", "historique": f"{histo} nuits",
                                   "brusques prévenus": f"{m['brusques prévenus >=5 min'].mean():.0%} ± {m['brusques prévenus >=5 min'].std():.0%}",
                                   "levers prévenus (habitude)": f"{m[COL_TOUS].mean():.0%}",
                                   "pré-alertes inutiles/nuit": round(m["pré-alertes inutiles / nuit"].mean(), 2),
                                   "nuits sans créneau": f"{m['nuits sans créneau (après 5 nuits)'].mean():.0%}",
                                   "_score": m["brusques prévenus >=5 min"].mean() - 0.5 * m["pré-alertes inutiles / nuit"].mean()})
        T = pd.DataFrame(lignes)
        print(T.drop(columns="_score").to_string(index=False))
        meilleur = T.loc[T._score.idxmax()]
        print(f"\nMeilleur compromis (brusques prévenus - 0,5 x pré-alertes inutiles) : seuil {meilleur.seuil}, "
              f"voisinage {meilleur.voisinage}, historique {meilleur.historique}")
        print("NB : le poids 0,5 est un CHOIX (un passage pour rien coûte moitié moins qu'un lever brusque non prévenu) ;"
              " à discuter avec des soignants.")
        T.drop(columns="_score").to_csv(os.path.join("resultats", "habitudes_sensibilite_SIMULE.csv"), index=False)
        return

    R = evaluer(simuler_nuits(b, cfg, a.nuits, a.graine, a.derive), a.seuil, a.voisinage, a.historique)
    print(f"Réglage : seuil {a.seuil:.0%}, voisinage ± {a.voisinage} min, historique {a.historique} nuits\n")
    print(R.drop(columns="apres_apprentissage").to_string(index=False))
    m = bilan(R)
    print("\n=== SYNTHÈSE (après les 5 premières nuits) ===")
    for k, v in m.items():
        print(f"  {k:45s} {v:.2f}" if isinstance(v, float) else f"  {k:45s} {v}")
    if a.derive:
        debut, duree, _ = DERIVE
        apres = R[(R.nuit > debut + duree) & (R.lever != "—")]
        print(f"  après la dérive (nuits > {debut + duree}) : levers prévenus par l'habitude >= 5 min "
              f"{(apres['avance habitude (min)'] >= 5).mean():.0%} ({len(apres)} levers)")
    R.to_csv(os.path.join("resultats", "habitudes_SIMULE.csv"), index=False)
    print("Fichier : resultats/habitudes_SIMULE.csv")


if __name__ == "__main__":
    main()
