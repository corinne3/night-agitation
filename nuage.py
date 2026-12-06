"""ÉTAPE 1 — NUAGE DE POINTS 3D SIMULÉ (comme un radar 60 GHz à nuage de points, version Raspberry Pi).

Construit à partir de :
- la POSTURE (réelle si posture.jsonl existe, sinon SIMULÉE : posture_simulee.jsonl)
- l'ÉNERGIE DE MOUVEMENT RÉELLE de l'accéléromètre (plus la personne bouge, plus le radar voit de points)

Puis :
- une BOÎTE VIRTUELLE autour du lit (comme sur l'image de l'article Qumea)
- une règle : part des points HORS de la boîte -> « sort du lit »
- une vue 3D animée (vidéo), étiquetée « NUAGE SIMULÉ »

Usage : python nuage.py data/session_20261204_011649 [--video nuage_3d.mp4] [--debut 150 --fin 420]
"""
import argparse
import json
import os

import numpy as np
import pandas as pd

# géométrie (mètres) : lit de 2 m x 0,9 m, matelas à 0,5 m de haut ; le bord « sortie » est y = 0,9
LIT = {"x": (0.0, 2.0), "y": (0.0, 0.9), "z": (0.40, 0.95)}

# silhouettes grossières : (centre x, centre y, centre z, demi-étendues x, y, z)
SILHOUETTES = {
    "couche": [(1.05, 0.45, 0.62, 0.80, 0.16, 0.08)],
    "assis": [(1.0, 0.80, 0.85, 0.15, 0.12, 0.32),      # tronc sur le bord
              (1.0, 1.05, 0.45, 0.15, 0.18, 0.08),      # cuisses qui sortent
              (1.0, 1.20, 0.22, 0.12, 0.08, 0.20)],     # jambes hors du lit
    "debout": [(1.0, 1.25, 0.95, 0.15, 0.12, 0.70)],
    "sol": [(1.0, 1.55, 0.12, 0.80, 0.18, 0.08)],
}


def charger(dossier):
    p = os.path.join(dossier, "posture.jsonl")
    simulee = not os.path.exists(p)
    if simulee:
        p = os.path.join(dossier, "posture_simulee.jsonl")
    pos = pd.DataFrame([json.loads(l) for l in open(p, encoding="utf-8") if l.strip()])[["ts", "evenement"]]
    pos.columns = ["ts", "posture"]
    acc = pd.read_csv(os.path.join(dossier, "accel.csv"))
    acc["norme"] = np.sqrt(acc.ax ** 2 + acc.ay ** 2 + acc.az ** 2)
    phases = [json.loads(l) for l in open(os.path.join(dossier, "phases.jsonl"), encoding="utf-8")]
    t0 = phases[0]["ts"]
    acc["s"] = ((acc.ts - t0) // 1).astype(int)
    energie = acc.groupby("s")["norme"].std()
    ref = np.median(energie.iloc[:60])
    pos["s"] = ((pos.ts - t0) // 1).astype(int)
    post = pos.groupby("s")["posture"].agg(lambda x: x.value_counts().idxmax())
    df = pd.DataFrame({"energie": energie, "posture": post}).dropna()
    df["ratio"] = df.energie / ref
    deb = {d["valeurs"]["phase"]: d["ts"] - t0 for d in phases if d["evenement"] == "debut"}
    df["phase"] = None
    for d, f in zip([x for x in phases if x["evenement"] == "debut"], [x for x in phases if x["evenement"] == "fin"]):
        df.loc[(df.index >= d["ts"] - t0) & (df.index < f["ts"] - t0), "phase"] = d["valeurs"]["phase"]
    return df, simulee, deb


def nuage(posture, ratio, rng):
    """Un nuage à un instant. Comme un vrai radar : peu de points quand on est immobile (seule la
    respiration est vue), beaucoup quand on bouge ; quelques faux échos dans la pièce."""
    if posture == "absent":
        posture = "couche"
    n = int(np.clip(8 + 18 * np.log1p(max(ratio - 1, 0) * 3), 8, 180))
    parts = SILHOUETTES[posture]
    pts = []
    for i in range(n):
        cx, cy, cz, ex, ey, ez = parts[rng.integers(len(parts))]
        pts.append([rng.uniform(cx - ex, cx + ex), rng.uniform(cy - ey, cy + ey), rng.uniform(cz - ez, cz + ez)])
    pts = np.array(pts) + rng.normal(0, 0.04, (n, 3))                  # imprécision du radar
    bruit = np.column_stack([rng.uniform(-0.5, 2.5, 3), rng.uniform(-0.5, 2.0, 3), rng.uniform(0, 2.0, 3)])
    return np.vstack([pts, bruit])


def hors_boite(pts):
    x, y, z = pts[:, 0], pts[:, 1], pts[:, 2]
    dedans = ((x >= LIT["x"][0]) & (x <= LIT["x"][1]) & (y >= LIT["y"][0]) & (y <= LIT["y"][1])
              & (z >= LIT["z"][0] - 0.05) & (z <= LIT["z"][1] + 0.6))
    return 1 - dedans.mean()


def boite(ax, couleur="#4a90d9"):
    (x0, x1), (y0, y1), (z0, z1) = LIT["x"], LIT["y"], (LIT["z"][0], LIT["z"][1] + 0.6)
    c = [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0), (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]
    for a, b in [(0, 1), (1, 2), (2, 3), (3, 0), (4, 5), (5, 6), (6, 7), (7, 4), (0, 4), (1, 5), (2, 6), (3, 7)]:
        ax.plot(*zip(c[a], c[b]), color=couleur, lw=1, alpha=0.8)
    ax.plot([x0, x1], [y1, y1], [z0, z0], color="#d62728", lw=2.5)   # le bord « sortie »


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dossier")
    ap.add_argument("--video", default="nuage_3d.mp4")
    ap.add_argument("--debut", type=int, default=150)
    ap.add_argument("--fin", type=int, default=420)
    ap.add_argument("--vitesse", type=float, default=8)
    ap.add_argument("--seuil", type=float, default=0.30, help="part des points hors de la boîte -> sort du lit")
    a = ap.parse_args()
    rng = np.random.default_rng(0)
    df, simulee, deb = charger(a.dossier)

    # --- calcul seconde par seconde
    lignes = []
    hors_prec = 0
    for s, r in df.iterrows():
        pts = nuage(r.posture, r.ratio, rng)
        h = hors_boite(pts)
        sort = h > a.seuil and hors_prec > a.seuil          # 2 s de suite : anti faux échos
        lignes.append({"t": s, "phase": r.phase, "posture": r.posture, "n_points": len(pts),
                       "part_hors_boite": round(h, 3), "sort_du_lit": sort})
        hors_prec = h
    res = pd.DataFrame(lignes)
    res.to_csv(os.path.join(a.dossier, "nuage_resume.csv"), index=False)
    t_lev = deb.get("lever")
    prem = res[res.sort_du_lit & (res.t >= (t_lev or 0) - 30)]
    print(f"{'⚠ NUAGE SIMULÉ à partir d une posture SIMULÉE' if simulee else 'Nuage simulé à partir de la posture RÉELLE'}"
          " et de l'énergie réelle de l'accéléromètre")
    print(f"Points par seconde : {res.n_points.min()} (immobile) à {res.n_points.max()} (forte agitation)")
    if t_lev is not None and len(prem):
        print(f"« Sort du lit » détecté {prem.t.iloc[0] - t_lev:+.0f} s par rapport au début du lever")
    print(f"Secondes « sort du lit » hors des phases de lever : "
          f"{int((res.sort_du_lit & ~res.phase.isin(['lever', 'debout', 'assis_retour', 'sol', 'releve'])).sum())}")

    # --- vidéo 3D
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.animation import FFMpegWriter
    fig = plt.figure(figsize=(12.8, 7.2), dpi=100)
    ax = fig.add_axes([0.0, 0.0, 0.68, 0.92], projection="3d")
    w = FFMpegWriter(fps=10, bitrate=3000)
    pas = a.vitesse / 10
    etiq = "NUAGE SIMULÉ" + (" — posture simulée" if simulee else "")
    with w.saving(fig, os.path.join(a.dossier, a.video), dpi=100):
        t = float(a.debut)
        while t <= a.fin:
            s = int(t)
            if s not in df.index:
                t += pas; continue
            r = df.loc[s]
            pts = nuage(r.posture, r.ratio, rng)
            h = hors_boite(pts)
            ligne = res[res.t == s].iloc[0]
            ax.cla()
            boite(ax)
            dedans = np.array([hors_boite(p[None, :]) == 0 for p in pts])
            ax.scatter(pts[dedans, 0], pts[dedans, 1], pts[dedans, 2], s=14, c="#f5c242", depthshade=False)
            ax.scatter(pts[~dedans, 0], pts[~dedans, 1], pts[~dedans, 2], s=18, c="#d62728", depthshade=False)
            ax.set_xlim(-0.3, 2.3); ax.set_ylim(-0.3, 2.0); ax.set_zlim(0, 2.0)
            ax.set_xlabel("longueur du lit (m)"); ax.set_ylabel("largeur (m)"); ax.set_zlabel("hauteur (m)")
            ax.view_init(elev=22, azim=-60 + 0.15 * (t - a.debut))       # caméra qui tourne doucement
            ax.set_facecolor("#10151f")
            fig.patch.set_facecolor("#10151f")
            for axe in (ax.xaxis, ax.yaxis, ax.zaxis):
                axe.label.set_color("#aab"); axe.set_tick_params(colors="#778")
            fig.texts.clear()
            fig.text(0.02, 0.95, "Radar 3D à nuage de points — vue 3D du lit", color="white", fontsize=16, weight="bold")
            fig.text(0.02, 0.91, etiq, color="#ffb347", fontsize=11, weight="bold")
            etat = "SORT DU LIT" if ligne.sort_du_lit else ("agitation" if r.ratio > 3 else "calme")
            coul = {"SORT DU LIT": "#d62728", "agitation": "#ee6a1c", "calme": "#2e9e4f"}[etat]
            fig.text(0.70, 0.80, etat, color=coul, fontsize=24, weight="bold")
            fig.text(0.70, 0.72, f"t = {s} s", color="white", fontsize=13)
            fig.text(0.70, 0.66, f"points vus : {len(pts)}", color="white", fontsize=13)
            fig.text(0.70, 0.60, f"hors de la boîte du lit : {h:.0%}", color="white", fontsize=13)
            fig.text(0.70, 0.54, f"posture : {r.posture}", color="white", fontsize=13)
            fig.text(0.70, 0.44, "• jaune : points dans la boîte du lit\n• rouge : points hors de la boîte\n"
                     "• trait rouge : bord de sortie\n\nPeu de points = personne immobile :\n"
                     "le radar voit surtout ce qui bouge.", color="#ccd", fontsize=11, va="top")
            fig.text(0.70, 0.08, f"Ce que je faisais vraiment :\n{r.phase}", color="#99a", fontsize=11)
            w.grab_frame()
            t += pas
    print(f"Vidéo : {os.path.join(a.dossier, a.video)}  |  Résumé : nuage_resume.csv")


if __name__ == "__main__":
    main()
