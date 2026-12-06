"""TEST CHIEN (semi-réel) : les VRAIES vibrations de Tobie (13 kg) sur le canapé, enregistrées avec phyphox,
ajoutées à une VRAIE phase calme d'une session (personne allongée immobile), puis passées dans la chaîne de détection.

Pourquoi additionner : l'accéléro mesure la somme des vibrations du canapé (la personne qui respire + le chien).
Ce qui est réel : le signal du chien, le signal de la personne, les phases.
Ce qui est artificiel (dit dans les résultats) : le MONTAGE. Le chien a été enregistré canapé vide, un autre jour ;
avec une personne allongée, le corps amortit et la transmission change ; le téléphone n'était peut-être pas au
même endroit. Et la webcam (radar simulé) ne voit PAS le chien ajouté.

Usage : python tobie.py data/tobie_20261206/accel_phyphox.csv data/session_20261204_011649 [--debut 10 --fin 64 --insertion 70]
  --debut / --fin : le passage du chien dans l'enregistrement phyphox (s)
  --insertion     : où le placer dans la session (s depuis le début, dans une phase calme)
"""
import argparse
import copy
import json
import os
import shutil

import numpy as np
import pandas as pd

from fusion import analyser
from indices import indices_session


def energie_1s(t, ax, ay, az):
    n = np.sqrt(ax ** 2 + ay ** 2 + az ** 2)
    return pd.Series(n).groupby((t // 1).astype(int)).std()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("phyphox_csv")
    ap.add_argument("session")
    ap.add_argument("--debut", type=float, default=10)
    ap.add_argument("--fin", type=float, default=64)
    ap.add_argument("--insertion", type=float, default=70)
    a = ap.parse_args()
    cfg = json.load(open("config.json", encoding="utf-8"))

    c = pd.read_csv(a.phyphox_csv)
    c = c.iloc[:, :4]; c.columns = ["t", "ax", "ay", "az"]
    e = energie_1s(c.t.values, c.ax.values, c.ay.values, c.az.values)
    vide = e[(e.index < a.debut) | ((e.index > a.fin) & (e.index < c.t.max() - 2))]
    chien = e[(e.index >= a.debut) & (e.index < a.fin)]
    print("=== Le signal de Tobie (énergie = écart-type de l'accélération sur 1 s) ===")
    print(f"  canapé vide          : médiane {vide.median():.4f}")
    print(f"  Tobie sur le canapé  : médiane {chien.median():.4f}, 10e centile {chien.quantile(.1):.4f}, "
          f"max {chien.max():.3f} ({len(chien)} s)")

    # ---- montage : Tobie ajoutée à une phase calme réelle
    dest = a.session.rstrip("/\\") + "_TOBIE_SEMI_REEL"
    if os.path.exists(dest):
        shutil.rmtree(dest)
    shutil.copytree(a.session, dest)
    acc = pd.read_csv(os.path.join(dest, "accel.csv"))
    ph = [json.loads(l) for l in open(os.path.join(dest, "phases.jsonl"), encoding="utf-8") if l.strip()]
    t0 = next(x["ts"] for x in ph if x["evenement"] == "debut")
    rel = acc.ts - t0 - a.insertion + a.debut                      # temps correspondant dans l'enregistrement du chien
    dedans = (rel >= a.debut) & (rel < a.fin)
    for col, cc in (("ax", "ax"), ("ay", "ay"), ("az", "az")):
        acc.loc[dedans, col] = acc.loc[dedans, col] + np.interp(rel[dedans], c.t, c[cc])
    acc.to_csv(os.path.join(dest, "accel.csv"), index=False)
    fen = (a.insertion, a.insertion + a.fin - a.debut)

    print(f"\n=== Montage : Tobie ajoutée de {fen[0]:.0f} à {fen[1]:.0f} s dans {os.path.basename(a.session)} "
          "(personne allongée immobile) ===")
    cas = [
        ("accéléro SEUL (tapis sous le matelas)", {"accel": True, "radar": False, "micro": True}, None),
        ("accéléro + radar, SANS la règle animal", {"accel": True, "radar": True, "micro": True}, None),
        ("accéléro + radar + règle animal, chien reconnu 100 % du temps (optimiste)",
         {"accel": True, "radar": True, "micro": True}, 1.0),
        ("accéléro + radar + règle animal, chien reconnu 78 % du temps (comme dans suivi.py, SIMULÉ)",
         {"accel": True, "radar": True, "micro": True}, 0.78),
    ]
    rng = np.random.default_rng(0)
    for nom, consent, reconnu in cas:
        df, phases, _ = indices_session(dest, cfg["periode_s"], {**consent, "posture": True})
        if reconnu is not None:          # ce que dirait le suivi radar : « un animal bouge » (pendant le passage du chien)
            dans = (df.t >= fen[0] - cfg["periode_s"]) & (df.t < fen[1])
            df["animal_bouge"] = dans & (rng.random(len(df)) < reconnu)
        out = analyser(df, copy.deepcopy(cfg))
        z = out[(out.t >= fen[0]) & (out.t < fen[1] + 30)]
        pendant = out[(out.t >= fen[0]) & (out.t < fen[1])]
        apres = out[(out.t >= fen[1]) & (out.t < fen[1] + 30)]
        print(f"\n  -> {nom}")
        print(f"     score médian pendant Tobie : {pendant.score.median():.1f}  (seuil « agitation forte » : "
              f"{cfg['detection']['seuil_forte_z']})")
        print(f"     niveaux pendant Tobie ({len(pendant)} périodes de 5 s) : "
              f"{pendant.niveau_nom.value_counts().to_dict()}")
        print(f"     niveaux dans les 30 s après son départ : {apres.niveau_nom.value_counts().to_dict()}")
        alerte = z[z.niveau >= 1]
        print(f"     -> {'1re alerte ' + str(int(alerte.t.iloc[0] - fen[0])) + ' s après le saut ; niveau max ' + str(int(z.niveau.max())) if len(alerte) else 'AUCUNE alerte'}")
    print(f"\nSession montée gardée dans {dest} (marquée SEMI_REEL). À ne jamais présenter comme une vraie nuit.")


if __name__ == "__main__":
    main()
