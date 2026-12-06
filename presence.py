"""PISTE (5/12) — Savoir si le canapé / lit est VIDE avec le seul accéléromètre, sans caméra.

Observation sur la session du 5/12 : allongée et immobile, l'énergie de l'accéléro reste vers 0,009
(sans doute la respiration et le cœur, transmis par le canapé) ; debout, canapé vide, elle tombe vers 0,005.

Règle fixée À L'AVANCE (pas ajustée sur les données) :
  référence = médiane de l'énergie sur la 1re minute calme (la personne est allongée)
  fenêtre de 1 s « VIDE » si énergie < 0,75 x référence
Puis on regarde, phase par phase, la part des fenêtres jugées « vide ».
Bon résultat : ~0 % quand elle est allongée, ~100 % debout.

Usage : python presence.py data/session_20261205_142337 [data/session_...]
"""
import os
import sys

import numpy as np
import pandas as pd

from indices import charger_phases

RATIO_VIDE = 0.75


def analyser(dossier):
    a = pd.read_csv(os.path.join(dossier, "accel.csv"))
    a["norme"] = np.sqrt(a.ax ** 2 + a.ay ** 2 + a.az ** 2)
    ph = charger_phases(dossier)
    t0 = ph[0][0] if ph else a.ts.min()
    a["s"] = ((a.ts - t0) // 1).astype(int)
    e = a[a.s >= 0].groupby("s")["norme"].std().rename("energie").to_frame()
    e["ts"] = t0 + e.index + 0.5
    e["phase"] = None
    for d, f, nom in ph:
        e.loc[(e.ts >= d) & (e.ts < f), "phase"] = nom
    ref = e.energie[(e.index < 60) & (e.phase == "calme")].median()
    e["vide"] = e.energie < RATIO_VIDE * ref
    print(f"\n=== {os.path.basename(dossier)} — référence allongée immobile : {ref:.4f} ; seuil « vide » : {RATIO_VIDE * ref:.4f}")
    t = (e.dropna(subset=["phase"]).groupby("phase", sort=False)
         .agg(secondes=("energie", "size"), energie_mediane=("energie", "median"),
              energie_p10=("energie", lambda x: x.quantile(0.1)), juge_vide=("vide", "mean")))
    t["juge_vide"] = (t.juge_vide * 100).round(0).astype(int).astype(str) + " %"
    print(t.round(4).to_string())
    return t


def main():
    for d in sys.argv[1:]:
        analyser(d)
    print("\nLecture : « lever » = assise au bord, ENCORE sur le canapé ; « debout » = canapé vide."
          "\nSi « debout » n'est pas nettement plus « vide » que les phases allongées, la piste ne tient pas.")


if __name__ == "__main__":
    main()
