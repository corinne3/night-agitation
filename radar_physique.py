"""ÉTAPE 2 — PHYSIQUE D'UN RADAR À NUAGE DE POINTS (simulée).

Ce que fait un vrai radar 60 GHz, et que l'étape 1 ignorait :
1. Il mesure la VITESSE de chaque point (effet Doppler) et SUPPRIME LES POINTS IMMOBILES
   (« suppression du fouillis statique » : murs, meubles... et une personne qui dort !).
   -> une personne immobile devient PRESQUE INVISIBLE dans le nuage.
2. Le signal faiblit avec la distance : les points loin du radar sont moins souvent détectés.
3. Faux échos : reflets sur les murs (« fantômes ») et objets qui bougent (ventilateur, rideau).
4. Parades des vrais produits :
   - CUMULER les points sur ~2 s pour reconstruire la silhouette ;
   - mesurer la RESPIRATION à part (phase du signal), quand la personne est immobile ;
   - filtrer ce qui sort de la pièce (fantômes).

Le reste (posture, énergie de mouvement réelle) vient de l'étape 1 (nuage.py).
Usage : python radar_physique.py data/session_20261204_011649 [--ventilateur] [--video radar_physique.mp4]
"""
import argparse
import os
from collections import deque

import numpy as np
import pandas as pd

from nuage import LIT, SILHOUETTES, boite, charger, hors_boite

RADAR = np.array([1.0, -0.6, 2.0])        # fixé au mur, en hauteur, face au lit
PIECE = {"x": (-0.5, 2.5), "y": (-0.6, 2.2), "z": (0.0, 2.5)}
V_MIN = 0.03                              # m/s : en dessous, le point est considéré immobile et supprimé
FPS_RADAR = 10
RESPIRATION_RPM = 14                      # fréquence respiratoire simulée (cycles/min)
VENTILATEUR = np.array([2.3, 1.9, 1.4])   # option --ventilateur : un objet qui bouge en permanence


def trame(posture, ratio, t, rng, ventilateur=False):
    """Une trame radar (1/10 s). Renvoie points (x, y, z, v) DÉTECTÉS, et les stats."""
    if posture == "absent":
        posture = "couche"
    parts = SILHOUETTES[posture]
    n = 60                                                     # réflecteurs sur le corps
    pts = []
    for _ in range(n):
        cx, cy, cz, ex, ey, ez = parts[rng.integers(len(parts))]
        pts.append([rng.uniform(cx - ex, cx + ex), rng.uniform(cy - ey, cy + ey), rng.uniform(cz - ez, cz + ez)])
    pts = np.array(pts)
    # vitesse : respiration (thorax, ~5 mm d'amplitude) + mouvement (proportionnel à l'agitation réelle)
    thorax = (pts[:, 0] > 1.2) & (pts[:, 0] < 1.8) if posture == "couche" else np.ones(n, bool)
    v_resp = 2 * np.pi * (RESPIRATION_RPM / 60) * 0.005 * np.cos(2 * np.pi * RESPIRATION_RPM / 60 * t) * thorax
    v_mouv = rng.normal(0, 0.05 * max(ratio - 1, 0) ** 0.7, n)
    v = v_resp + v_mouv
    # probabilité de détection : vitesse au-dessus du seuil ET signal assez fort (distance)
    r = np.linalg.norm(pts - RADAR, axis=1)
    p_vitesse = 1 - np.exp(-(np.abs(v) / V_MIN) ** 2)
    p_distance = np.clip((2.2 / r) ** 2, 0, 1)
    garde = rng.random(n) < 0.85 * p_vitesse * p_distance
    det = np.column_stack([pts[garde] + rng.normal(0, 0.04, (garde.sum(), 3)), v[garde]])
    # fantômes : reflet de quelques points sur le mur du fond (y = 2,4 m) -> hors de la pièce
    fantomes = det[rng.random(len(det)) < 0.15].copy()
    if len(fantomes):
        fantomes[:, 1] = 4.8 - fantomes[:, 1]
    autres = [fantomes]
    if ventilateur:                                            # objet qui bouge : toujours visible
        k = rng.integers(1, 4)
        autres.append(np.column_stack([VENTILATEUR + rng.normal(0, 0.08, (k, 3)), rng.normal(0.4, 0.1, k)]))
    tout = np.vstack([det] + [a for a in autres if len(a)]) if len(det) or any(len(a) for a in autres) else np.zeros((0, 4))
    return tout, {"corps_detectes": int(garde.sum()), "fantomes": len(fantomes)}


def dans_piece(p):
    return ((p[:, 0] >= PIECE["x"][0]) & (p[:, 0] <= PIECE["x"][1]) & (p[:, 1] >= PIECE["y"][0])
            & (p[:, 1] <= PIECE["y"][1]) & (p[:, 2] >= PIECE["z"][0]) & (p[:, 2] <= PIECE["z"][1]))


def respiration(ratio, rng):
    """Mesure de la respiration par la phase du signal : fiable seulement si la personne est immobile."""
    return round(RESPIRATION_RPM + rng.normal(0, 0.7), 1) if ratio < 1.6 else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dossier")
    ap.add_argument("--ventilateur", action="store_true", help="ajoute un objet qui bouge dans la pièce")
    ap.add_argument("--cumul_s", type=float, default=2.0)
    ap.add_argument("--seuil", type=float, default=0.30)
    ap.add_argument("--video", default="radar_physique.mp4")
    ap.add_argument("--debut", type=int, default=150)
    ap.add_argument("--fin", type=int, default=420)
    ap.add_argument("--vitesse", type=float, default=8)
    a = ap.parse_args()
    rng = np.random.default_rng(1)
    df, simulee, deb = charger(a.dossier)
    t_lev = deb.get("lever")

    cumul = deque(maxlen=int(a.cumul_s * FPS_RADAR))
    lignes, hors_prec = [], 0
    for s, r in df.iterrows():
        n_inst, n_corps, n_fant = [], 0, 0
        for k in range(FPS_RADAR):
            p, st = trame(r.posture, r.ratio, s + k / FPS_RADAR, rng, a.ventilateur)
            n_inst.append(len(p)); n_corps += st["corps_detectes"]; n_fant += st["fantomes"]
            cumul.append(p)
        c = np.vstack([x for x in cumul if len(x)]) if any(len(x) for x in cumul) else np.zeros((0, 4))
        c_filtre = c[dans_piece(c)] if len(c) else c
        h = hors_boite(c_filtre[:, :3]) if len(c_filtre) >= 5 else 0.0
        sort = h > a.seuil and hors_prec > a.seuil
        lignes.append({"t": s, "phase": r.phase, "posture": r.posture,
                       "points_par_trame": np.mean(n_inst), "points_cumules_2s": len(c_filtre),
                       "invisible": np.mean(n_inst) < 3, "fantomes_par_s": n_fant,
                       "respiration_rpm": respiration(r.ratio, rng), "part_hors_boite": round(h, 3),
                       "sort_du_lit": sort})
        hors_prec = h
    res = pd.DataFrame(lignes)
    res.to_csv(os.path.join(a.dossier, "radar_physique_resume" + ("_ventilateur" if a.ventilateur else "") + ".csv"), index=False)

    print(f"{'⚠ ' if simulee else ''}Radar SIMULÉ (physique) — posture {'SIMULÉE' if simulee else 'réelle'}, "
          f"mouvement réel{' — AVEC ventilateur' if a.ventilateur else ''}")
    g = res.groupby(res.phase.fillna("?"), sort=False)
    tab = pd.DataFrame({"points/trame": g.points_par_trame.mean().round(1),
                        "% secondes invisible": (g.invisible.mean() * 100).round(0),
                        f"points cumulés {a.cumul_s:.0f} s": g.points_cumules_2s.mean().round(0),
                        "respiration mesurée": g.respiration_rpm.apply(lambda x: f"{x.notna().mean():.0%}")})
    print(tab.loc[[p for p in ["calme", "agitation_legere", "agitation_forte", "lever", "pause", "silence", "parole_forte"] if p in tab.index]].to_string())
    prem = res[res.sort_du_lit & (res.t >= (t_lev or 0) - 30)]
    if t_lev is not None and len(prem):
        print(f"\n« Sort du lit » (nuage cumulé + filtre pièce) : {prem.t.iloc[0] - t_lev:+.0f} s par rapport au lever")
    faux = int((res.sort_du_lit & ~res.phase.isin(["lever", "pause", "debout", "assis_retour", "sol", "releve"])).sum())
    print(f"Secondes « sort du lit » à tort : {faux}" + ("  <- le ventilateur trompe la règle de la boîte : "
                                                        "il faut regrouper les points (étape 3)" if a.ventilateur and faux else ""))

    # ---- vidéo : instantané vs cumulé
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.animation import FFMpegWriter
    fig = plt.figure(figsize=(12.8, 7.2), dpi=100)
    fig.patch.set_facecolor("#10151f")
    ax1 = fig.add_axes([0.0, 0.14, 0.40, 0.64], projection="3d")
    ax2 = fig.add_axes([0.38, 0.14, 0.40, 0.64], projection="3d")
    w = FFMpegWriter(fps=10, bitrate=3000)
    rng_v = np.random.default_rng(2)
    cumul_v = deque(maxlen=int(a.cumul_s * FPS_RADAR))
    pas = a.vitesse / 10
    with w.saving(fig, os.path.join(a.dossier, a.video), dpi=100):
        t = float(a.debut)
        while t <= a.fin:
            s = int(t)
            if s not in df.index:
                t += pas; continue
            r = df.loc[s]
            for k in range(int(pas * FPS_RADAR)):
                p, _ = trame(r.posture, r.ratio, t + k / FPS_RADAR, rng_v, a.ventilateur)
                cumul_v.append(p)
            inst = cumul_v[-1]
            c = np.vstack([x for x in cumul_v if len(x)]) if any(len(x) for x in cumul_v) else np.zeros((0, 4))
            ligne = res[res.t == s].iloc[0]
            for ax, pts, titre in ((ax1, inst, "1 trame radar (0,1 s)"), (ax2, c, f"cumul sur {a.cumul_s:.0f} s + filtre pièce")):
                ax.cla(); ax.set_facecolor("#10151f"); boite(ax)
                if ax is ax2 and len(pts):
                    pts = pts[dans_piece(pts)]
                if len(pts):
                    ax.scatter(pts[:, 0], pts[:, 1], pts[:, 2], s=14, c=np.clip(np.abs(pts[:, 3]) / 0.3, 0, 1),
                               cmap="autumn_r", depthshade=False, vmin=0, vmax=1)
                ax.set_xlim(-0.5, 2.5); ax.set_ylim(-0.6, 2.2); ax.set_zlim(0, 2.2)
                ax.view_init(elev=24, azim=-60)
                ax.set_title(f"{titre}\n{len(pts)} points", color="white", fontsize=12)
                for axe in (ax.xaxis, ax.yaxis, ax.zaxis):
                    axe.set_tick_params(colors="#556"); axe.set_ticklabels([])
            fig.texts.clear()
            fig.text(0.02, 0.94, "Ce que voit VRAIMENT un radar à nuage de points", color="white", fontsize=17, weight="bold")
            fig.text(0.02, 0.90, "RADAR SIMULÉ — posture simulée, mouvement réel" if simulee else "RADAR SIMULÉ — mouvement et posture réels",
                     color="#ffb347", fontsize=11, weight="bold")
            etat = "SORT DU LIT" if ligne.sort_du_lit else ("PERSONNE INVISIBLE (immobile)" if ligne.invisible else "agitation")
            coul = {"SORT DU LIT": "#d62728", "agitation": "#ee6a1c"}.get(etat, "#7fb3ff")
            fig.text(0.79, 0.78, etat.replace(" (", "\n("), color=coul, fontsize=17, weight="bold", va="top")
            resp = ligne.respiration_rpm
            fig.text(0.79, 0.60, f"Respiration (phase du signal) :\n{'%.0f /min' % resp if pd.notna(resp) else 'non mesurable (mouvement)'}",
                     color="white", fontsize=12, va="top")
            fig.text(0.79, 0.45, f"t = {s} s\nCe que je faisais :\n{ligne.phase}", color="#99a", fontsize=11, va="top")
            fig.text(0.02, 0.06, "Le radar supprime ce qui est immobile : une personne qui dort disparaît presque du nuage.\n"
                     "Parades : cumuler les points sur 2 s, et mesurer la respiration à part. Couleur = vitesse du point.",
                     color="#ccd", fontsize=11)
            w.grab_frame()
            t += pas
    print(f"Vidéo : {os.path.join(a.dossier, a.video)}  |  Résumé : radar_physique_resume.csv")


if __name__ == "__main__":
    main()
