"""Nuit simulée de 8 h, construite à partir des NIVEAUX RÉELS mesurés sur une session.

Pour chaque période de 5 s, on tire au hasard une période réelle de la bonne phase
(calme, agitation légère/forte, lever, parole) : les valeurs restent réalistes.

Scénarios par nuit :
- retournements normaux (1 période d'agitation forte, ~20 par nuit)
- l'animal qui bouge (radar seulement, quelques fois)
- de la parole/télé au loin (micro seulement, ~10 min)
- et, si scenario = "lever" : 20 min d'agitation légère -> 5 min forte -> lever

Usage :  python simulateur.py data/session_20261204_011649 --nuits 30
Mesure  : avance moyenne sur le lever, fausses alertes par nuit, comparé à un tapis naïf.
"""
import argparse
import json

import numpy as np
import pandas as pd

from fusion import analyser, baseline_tapis
from indices import indices_session

COLS = ["accel", "radar", "radar_cy", "micro_db", "micro_db_max", "micro_medium"]


def banque(df):
    b = {}
    for nom, motif in {"calme": r"^(calme|silence)", "legere": r"^agitation_legere", "forte": r"^agitation_forte",
                       "lever": r"^lever", "parole": r"^(parole|phrases)"}.items():
        b[nom] = df[df.phase.fillna("").str.match(motif)][COLS].reset_index(drop=True)
    return b


def nuit(b, rng, periode=5, heures=8, scenario="lever", i_lever=None, brusque=False):
    """i_lever : indice (période) du lever imposé ; brusque : lever SANS agitation avant (ex. envie pressante)."""
    n = int(heures * 3600 / periode)
    etiq = np.array(["calme"] * n, dtype=object)
    for i in rng.choice(np.arange(200, n - 200), 20, replace=False):       # retournements
        etiq[i] = "forte"
    t_lever = None
    if scenario == "lever":
        t_lever = int(rng.integers(int(n * 0.4), n - 400)) if i_lever is None else int(i_lever)
        if not brusque:
            etiq[t_lever - 300:t_lever - 60] = "legere"      # 20 min
            etiq[t_lever - 60:t_lever] = "forte"             # 5 min
        etiq[t_lever:t_lever + 6] = "lever"
    lignes = [b[e].iloc[rng.integers(len(b[e]))].copy() for e in etiq]
    d = pd.DataFrame(lignes).reset_index(drop=True)
    for i in rng.choice(np.arange(200, n - 50), 5, replace=False):           # animal : radar seul
        d.loc[i:i + 1, "radar"] = b["forte"].radar.sample(2, random_state=int(rng.integers(1e9))).values
        etiq[i] = etiq[i] if etiq[i] != "calme" else "animal"
    debut_tv = int(rng.integers(200, n - 200))                               # parole/télé au loin
    tv = b["parole"].sample(120, replace=True, random_state=int(rng.integers(1e9)))
    d.loc[debut_tv:debut_tv + 119, ["micro_db", "micro_db_max", "micro_medium"]] = tv[["micro_db", "micro_db_max", "micro_medium"]].values
    d["t"] = np.arange(n) * periode
    d["phase"] = etiq
    d["ts"] = d["t"]
    return d, (t_lever * periode if t_lever is not None else None)


def compter_alertes(niveaux_ou_bool, periode, fenetre_s=60):
    """Nombre d'ALERTES distinctes (fronts montants, regroupés sur 1 min)."""
    s = np.asarray(niveaux_ou_bool) > 0
    fronts = np.flatnonzero(s[1:] & ~s[:-1]) + 1
    n, dernier = 0, -1e9
    for f in fronts:
        if f * periode - dernier >= fenetre_s:
            n += 1; dernier = f * periode
    return n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dossier")
    ap.add_argument("--nuits", type=int, default=20)
    ap.add_argument("--graine", type=int, default=0)
    a = ap.parse_args()
    cfg = json.load(open("config.json", encoding="utf-8"))
    df, _, _ = indices_session(a.dossier, cfg["periode_s"])
    b = banque(df)
    rng = np.random.default_rng(a.graine)
    res = []
    for k in range(a.nuits):
        scen = "lever" if k % 2 == 0 else "calme"
        d, t_lever = nuit(b, rng, cfg["periode_s"], scenario=scen)
        # référence : la première heure (phase I), comme chez un patient installé le soir
        cfg_n = dict(cfg); cfg_n["phase1_s"] = 3600
        out = analyser(d, cfg_n)
        tapis = baseline_tapis(d, cfg_n).values
        fin_fa = (t_lever - 300 * cfg["periode_s"]) if t_lever else None   # avant l'épisode réel
        masque_fa = (out.t >= 3600) & ((out.t < fin_fa) if fin_fa else True)
        r = {"nuit": k, "scenario": scen,
             "fausses_alertes_systeme": compter_alertes(out.niveau.where(masque_fa, 0), cfg["periode_s"]),
             "fausses_alertes_tapis": compter_alertes(np.where(masque_fa, tapis, False), cfg["periode_s"])}
        if t_lever:
            alertes = out[(out.niveau >= 1) & (out.t >= fin_fa)]
            r["avance_min"] = round((t_lever - alertes.t.iloc[0]) / 60, 1) if len(alertes) else None
            tap = out.t[(tapis) & (out.t >= fin_fa)]
            r["avance_tapis_min"] = round((t_lever - tap.iloc[0]) / 60, 1) if len(tap) else None
        res.append(r)
    R = pd.DataFrame(res)
    print(R.to_string(index=False))
    print("\n=== SYNTHÈSE ===")
    print(f"Nuits simulées : {len(R)} (dont {int((R.scenario == 'lever').sum())} avec un lever)")
    print(f"Fausses alertes par nuit : système {R.fausses_alertes_systeme.mean():.1f}  |  tapis naïf {R.fausses_alertes_tapis.mean():.1f}")
    L = R[R.scenario == "lever"]
    print(f"Avance moyenne avant le lever : système {L.avance_min.mean():.1f} min  |  tapis {L.avance_tapis_min.mean():.1f} min")
    print(f"Levers détectés à l'avance : {int(L.avance_min.notna().sum())}/{len(L)}")
    R.to_csv(f"{a.dossier}/simulation_nuits.csv", index=False)


if __name__ == "__main__":
    main()
