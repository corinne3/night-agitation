"""Graphique de contrôle d'une session : les 3 capteurs + les phases du protocole.

Usage : python analyse_rapide.py data/session_XXXX
"""
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from schema import lire_jsonl

COULEURS = {"calme": "#d9f0d3", "agitation_legere": "#fee8c8", "agitation_forte": "#fdbb84",
            "lever": "#e34a33", "pause": "#eeeeee", "silence": "#deebf7", "parole_forte": "#9ecae1",
            "toux": "#c6dbef", "phrases_sans_mot": "#e5d8bd", "parole_normale": "#c7e9c0",
            "silence_fin": "#deebf7"}


def main(dossier):
    ph = lire_jsonl(os.path.join(dossier, "phases.jsonl"))
    t0 = ph[0]["ts"]
    debuts = [p for p in ph if p["evenement"] == "debut"]
    fins = [p for p in ph if p["evenement"] == "fin"]
    tobie = [p["ts"] - t0 for p in ph if p["evenement"] == "tobie_bouge"]

    fig, axes = plt.subplots(3, 1, figsize=(14, 9), sharex=True)
    titres = []

    # Accéléro : écart-type de la norme par seconde (= énergie de mouvement)
    p = os.path.join(dossier, "accel.csv")
    if os.path.exists(p) and os.path.getsize(p) > 20:
        a = pd.read_csv(p)
        a["t"] = a["ts"] - t0
        a["norme"] = np.sqrt(a.ax ** 2 + a.ay ** 2 + a.az ** 2)
        s = a.groupby(a["t"].round(0))["norme"].std()
        axes[0].plot(s.index, s.values, lw=1)
        axes[0].set_yscale("log")
        titres.append(f"accel {len(a)} pts")
    axes[0].set_ylabel("Accéléro\nénergie (log)")

    p = os.path.join(dossier, "micro.jsonl")
    if os.path.exists(p):
        m = pd.DataFrame([{"t": r["ts"] - t0, **r["valeurs"]} for r in lire_jsonl(p)])
        if len(m):
            axes[1].plot(m.t, m.db, lw=1, label="dB moyen")
            axes[1].plot(m.t, m.db_max_100ms, lw=0.8, alpha=0.6, label="dB max 100 ms")
            axes[1].legend(loc="upper right", fontsize=8)
            titres.append(f"micro {len(m)} s")
    axes[1].set_ylabel("Micro\nniveau (dBFS)")

    p = os.path.join(dossier, "radar.jsonl")
    if os.path.exists(p):
        r = pd.DataFrame([{"t": x["ts"] - t0, **x["valeurs"]} for x in lire_jsonl(p)])
        if len(r):
            s = r.groupby(r.t.round(0))["energie_mouvement"].mean()
            axes[2].plot(s.index, s.values, lw=1)
            titres.append(f"radar {len(r)} mesures")
    axes[2].set_ylabel("Radar simulé\nénergie mouvement")
    axes[2].set_xlabel("secondes depuis le début")

    for d, f in zip(debuts, fins):
        ph_ = d["valeurs"]["phase"]
        c = COULEURS.get(ph_, "#f2e6ff" if ph_.startswith("mot:") else "#ffffff")
        for ax in axes:
            ax.axvspan(d["ts"] - t0, f["ts"] - t0, color=c, alpha=0.6, lw=0)
        axes[0].text((d["ts"] + f["ts"]) / 2 - t0, 1.02, ph_.replace("mot:", ""), rotation=60,
                     fontsize=7, transform=axes[0].get_xaxis_transform(), ha="center", va="bottom")
    for t in tobie:
        for ax in axes:
            ax.axvline(t, color="purple", ls="--", lw=1)

    fig.suptitle(f"{os.path.basename(dossier)} — " + " | ".join(titres), y=0.995)
    fig.tight_layout()
    out = os.path.join(dossier, "controle.png")
    fig.savefig(out, dpi=110)
    print(f"Graphique : {out}")

    # petit tableau par phase
    lignes = []
    for d, f in zip(debuts, fins):
        ligne = {"phase": d["valeurs"]["phase"]}
        if "a" in locals():
            seg = a[(a.ts >= d["ts"]) & (a.ts < f["ts"])]
            ligne["accel_std"] = round(seg.norme.std(), 4) if len(seg) else None
        if "m" in locals() and len(m):
            seg = m[(m.t >= d["ts"] - t0) & (m.t < f["ts"] - t0)]
            ligne["micro_db"] = round(seg.db.mean(), 1) if len(seg) else None
        if "r" in locals() and len(r):
            seg = r[(r.t >= d["ts"] - t0) & (r.t < f["ts"] - t0)]
            ligne["radar_energie"] = round(seg.energie_mouvement.mean(), 2) if len(seg) else None
        lignes.append(ligne)
    print(pd.DataFrame(lignes).to_string(index=False))


if __name__ == "__main__":
    main(sys.argv[1])
