"""ÉTAPE 1 (données réelles) — Chargeur du jeu de données public mm-ADL (radar 60 GHz TI IWR6843).

mm-ADL : 11 participants, radar à 1,5 m de haut, protocoles walk / sit / lie / fall.
Source : Han, Wang, Bolic — Zenodo, DOI 10.5281/zenodo.22405011 (licence à préciser par les auteurs :
les données ne sont PAS redistribuées dans ce dépôt).

Alignement (règle déclarée, comme le demande DATA_FORMAT.md) :
- frame_labels.csv donne le DÉBUT de chaque segment (image caméra) ; le label vaut jusqu'au segment suivant ;
- timestamps.csv donne l'heure Unix de chaque image caméra ;
- chaque image RADAR prend le label du dernier segment commencé avant son heure ;
- les segments « DELETE » sont exclus.

Par image radar on calcule (points suivis seulement, target_id 0–252) :
  n_points, vitesse moyenne |v|, énergie = somme des |v|, hauteurs (z au-dessus du sol), centre.

Usage : python mmadl.py                       -> résumé + graphique de sub-01 / lie / run-01
        python mmadl.py --sujet sub-03 --protocole lie --run run-02
        python mmadl.py --tous                -> tableau « personne immobile = invisible ? » sur tout le jeu
"""
import argparse
import os

import numpy as np
import pandas as pd

RACINE = os.path.join("data", "mm-adl", "mm-ADL-v1.0")
HAUTEUR_RADAR = 1.5                     # radar sur trépied à 1,5 m, sans inclinaison (README)
ABREGES = {"Walking": "marche", "Falling": "chute", "Transition-LayFloor-to-Stand": "sol→debout",
           "Transition-Stand-to-Sit": "debout→assis", "Transition-Sit-to-LayBed": "assis→couché",
           "Transition-LayBed-to-Sit": "couché→assis", "Transition-Sit-to-Stand": "assis→debout",
           "Sit-Stationary": "assis", "LayBed-Stationary": "couché", "LayFloor-Stationary": "au sol"}


def chemin(sujet, protocole, run, racine=RACINE):
    return os.path.join(racine, "recordings", sujet, f"protocol-{protocole}", run)


def lister(racine=RACINE, protocole=None):
    man = pd.read_csv(os.path.join(racine, "metadata", "recording_manifest.csv"))
    if protocole:
        man = man[man.collection_protocol == protocole]
    man = man[[os.path.exists(os.path.join(racine, p, "radar_data.csv")) for p in man.release_path]]
    return man


# coquilles connues dans les annotations -> nom officiel (label_taxonomy.csv)
OFFICIELS = ["Walking", "Falling", "Transition-LayFloor-to-Stand", "Transition-Stand-to-Sit",
             "Transition-Sit-to-LayBed", "Transition-LayBed-to-Sit", "Transition-Sit-to-Stand",
             "Sit-Stationary", "LayBed-Stationary", "LayFloor-Stationary"]
EXCLUS = {"DELETE", "END"}              # segments supprimés par les annotateurs / fin d'enregistrement


def normaliser(label):
    """Corrige la casse (ex. « Transition-Sit-to-Laybed ») ; END et DELETE -> exclus."""
    l = str(label).strip()
    if l.upper() in EXCLUS:
        return "DELETE"
    return next((o for o in OFFICIELS if o.lower() == l.lower()), l)


def segments(dossier):
    """Segments étiquetés en temps Unix : (début, fin, label)."""
    lab = pd.read_csv(os.path.join(dossier, "frame_labels.csv"))
    lab["Label"] = lab.Label.map(normaliser)
    ts = pd.read_csv(os.path.join(dossier, "timestamps.csv")).set_index("Frame")["Timestamp"]
    lab = lab[lab.Frame.isin(ts.index)].sort_values("Frame")
    lab["debut"] = lab.Frame.map(ts)
    lab["fin"] = lab.debut.shift(-1).fillna(ts.max())
    return lab[["debut", "fin", "Label"]].reset_index(drop=True)


def images_radar(dossier, segs=None):
    """Une ligne par image radar, avec ses indicateurs et son label aligné."""
    r = pd.read_csv(os.path.join(dossier, "radar_data.csv"), on_bad_lines="skip", low_memory=False)
    r = r.apply(pd.to_numeric, errors="coerce").dropna(subset=["Frame Number", "timestamp", "Z"])
    t_img = r.groupby("Frame Number").timestamp.first()
    suivis = r[(r.target_id >= 0) & (r.target_id <= 252)].copy()
    suivis["z_sol"] = suivis.Z + HAUTEUR_RADAR
    suivis["av"] = suivis.velocity.abs()
    g = suivis.groupby("Frame Number")
    df = pd.DataFrame({
        "t": t_img,
        "n_points": g.size(),
        "v_moy": g.av.mean(),
        "energie": g.av.sum(),
        "z_p90": g.z_sol.quantile(0.9),
        "z_p50": g.z_sol.median(),
        "z_p10": g.z_sol.quantile(0.1),
        "z_std": g.z_sol.std(),
        "v_p90": g.av.quantile(0.9),
        "xy_etendue": g.X.std().fillna(0) + g.Y.std().fillna(0),
        "x": g.X.mean(), "y": g.Y.mean(),
        "n_cibles": g.target_id.nunique(),
    }).sort_index()
    df[["n_points", "energie", "n_cibles"]] = df[["n_points", "energie", "n_cibles"]].fillna(0)
    segs = segments(dossier) if segs is None else segs
    idx = np.searchsorted(segs.debut.values, df.t.values, side="right") - 1
    df["label"] = np.where(idx >= 0, segs.Label.values[np.clip(idx, 0, None)], None)
    df.loc[df.t < segs.debut.min(), "label"] = None
    df.loc[df.label == "DELETE", "label"] = None
    df["t_rel"] = df.t - df.t.min()
    return df.reset_index().rename(columns={"Frame Number": "image"})


def resume(df):
    g = df.dropna(subset=["label"]).groupby("label")
    tab = pd.DataFrame({"images": g.size(), "points/image (médiane)": g.n_points.median(),
                        "% images vides": (g.n_points.apply(lambda s: (s == 0).mean()) * 100).round(0),
                        "|v| moyen (m/s)": g.v_moy.mean().round(3), "hauteur p90 (m)": g.z_p90.median().round(2)})
    tab.index = [ABREGES.get(i, i) for i in tab.index]
    return tab


def graphique(df, segs, sortie, t_max=180):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    d = df[df.t_rel <= t_max]
    t0 = df.t.min()
    fig, ax = plt.subplots(3, 1, figsize=(14, 8), sharex=True)
    ax[0].plot(d.t_rel, d.n_points, lw=0.8); ax[0].set_ylabel("points suivis\npar image")
    ax[1].plot(d.t_rel, d.energie.rolling(5, min_periods=1).mean(), lw=0.8, color="#d62728")
    ax[1].set_ylabel("énergie de mouvement\n(somme |v|, lissée)")
    ax[2].plot(d.t_rel, d.z_p90, lw=0.8, color="#2ca02c"); ax[2].set_ylabel("hauteur p90 (m)")
    ax[2].set_xlabel("secondes")
    coul = {"LayBed-Stationary": "#cfe2f3", "Transition-LayBed-to-Sit": "#f4b6b6", "Transition-Sit-to-Stand": "#fde0c5",
            "Transition-Sit-to-LayBed": "#e0d4f5", "Transition-Stand-to-Sit": "#e8e8e8"}
    for _, s in segs.iterrows():
        a, b = s.debut - t0, s.fin - t0
        if a > t_max:
            break
        for x in ax:
            x.axvspan(a, b, color=coul.get(s.Label, "#ffffff"), alpha=0.7, lw=0)
        if s.Label in ("LayBed-Stationary", "Transition-LayBed-to-Sit"):
            ax[0].text((a + b) / 2, 1.01, ABREGES[s.Label], transform=ax[0].get_xaxis_transform(),
                       ha="center", fontsize=7, rotation=60)
    fig.suptitle(f"{sortie.split(os.sep)[-1]} — bleu : couché · rouge : couché→assis · orange : assis→debout", y=0.995)
    fig.tight_layout(); fig.savefig(sortie, dpi=110); plt.close(fig)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sujet", default="sub-01")
    ap.add_argument("--protocole", default="lie")
    ap.add_argument("--run", default="run-01")
    ap.add_argument("--tous", action="store_true", help="résumé sur tous les enregistrements du protocole")
    a = ap.parse_args()
    os.makedirs("resultats_mmadl", exist_ok=True)
    if a.tous:
        tabs = []
        for _, m in lister(protocole=a.protocole).iterrows():
            df = images_radar(os.path.join(RACINE, m.release_path))
            t = resume(df); t["sujet"] = m.subject_id; tabs.append(t.reset_index())
            print(f"  {m.recording_id} : {len(df)} images")
        T = pd.concat(tabs).groupby("index").agg({"images": "sum", "points/image (médiane)": "median",
                                                  "% images vides": "mean", "|v| moyen (m/s)": "mean",
                                                  "hauteur p90 (m)": "median"}).round(2)
        print(f"\n=== Protocole {a.protocole}, tous sujets ===\n{T.to_string()}")
        T.to_csv(os.path.join("resultats_mmadl", f"resume_{a.protocole}.csv"))
        return
    d = chemin(a.sujet, a.protocole, a.run)
    segs = segments(d)
    df = images_radar(d, segs)
    duree = df.t.max() - df.t.min()
    print(f"{a.sujet} / {a.protocole} / {a.run} : {len(df)} images radar sur {duree:.0f} s "
          f"({len(df) / duree:.1f} images/s), {len(segs)} segments étiquetés")
    print(resume(df).to_string())
    sortie = os.path.join("resultats_mmadl", f"{a.sujet}_{a.protocole}_{a.run}.png")
    graphique(df, segs, sortie)
    print(f"Graphique (3 premières minutes) : {sortie}")


if __name__ == "__main__":
    main()
