"""ÉTAPE 3 — REGROUPER les points (DBSCAN), SUIVRE chaque silhouette dans le temps (filtre de Kalman),
et RECONNAÎTRE ce que c'est : personne, animal (le « cas Tobie »), objet qui bouge (ventilateur).

Problème montré à l'étape 2 : la règle de la boîte, appliquée à TOUS les points, se fait piéger par
un ventilateur (251 s d'alerte à tort) — et le serait aussi par un chien qui passe au bord du lit.
Solution des vrais radars :
  1. DBSCAN : regroupe les points proches en « grappes » (une grappe ≈ un objet)
  2. Kalman  : relie les grappes d'une seconde à l'autre -> des PISTES avec un numéro stable ;
               garde la piste en vie quand la personne devient invisible (immobile)
  3. Classe de chaque piste, avec des règles lisibles :
       objet fixe qui bouge (ne se déplace jamais, bouge tout le temps) -> ventilateur, rideau
       petite silhouette (moins de 0,9 m dans toutes les directions)    -> animal
       sinon                                                             -> personne
  4. La règle « sort du lit » ne s'applique QU'À LA PISTE PERSONNE.

Usage : python suivi.py data/session_20261204_011649 [--sans-chien] [--sans-ventilateur] [--video suivi_3d.mp4]
"""
import argparse
import os

import numpy as np
import pandas as pd
from scipy.optimize import linear_sum_assignment
from sklearn.cluster import DBSCAN

from nuage import boite, charger, hors_boite
from radar_physique import FPS_RADAR, dans_piece, trame

# ------------------------------------------------------------------ le chien (simulé)
# Tobie dort au pied du lit (invisible, immobile), se lève et se promène quelques fois,
# notamment le long du bord du lit (piège pour la règle de la boîte).
PROMENADES = [(120, 140), (225, 245), (360, 385), (470, 490)]
# visites d'une 2e personne (soignant ou proche), debout à côté du lit : pendant le calme, puis pendant le lever
VISITES = [(150, 175), (296, 340)]


def visiteur(t, rng):
    """Une personne DEBOUT qui entre, reste à côté du lit, puis repart (toujours un peu en mouvement)."""
    a, b = next(((a, b) for a, b in VISITES if a <= t < b), (None, None))
    if a is None:
        return np.zeros((0, 4))
    u = (t - a) / (b - a)
    y = 2.1 - 0.5 * min(u * 4, 1) + 0.5 * max(u * 4 - 3, 0)         # arrive, reste, repart
    centre = np.array([1.2, y, 0.9])
    n = 40
    pts = centre + rng.uniform(-1, 1, (n, 3)) * np.array([0.18, 0.12, 0.75])
    v = rng.normal(0, 0.15, n)
    garde = rng.random(n) < 0.8 * (1 - np.exp(-(np.abs(v) / 0.03) ** 2))
    return np.column_stack([pts[garde] + rng.normal(0, 0.04, (garde.sum(), 3)), v[garde]])


def chien(t, rng):
    """Points radar du chien à l'instant t (le radar ne voit que s'il bouge)."""
    en_marche = any(a <= t < b for a, b in PROMENADES)
    if en_marche:
        a, b = next((a, b) for a, b in PROMENADES if a <= t < b)
        u = (t - a) / (b - a)                                  # trajet : longe le bord du lit
        centre = np.array([0.2 + 1.6 * u, 1.15 + 0.1 * np.sin(6 * u), 0.25])
        v_sigma = 0.35
    else:
        centre = np.array([0.3, 0.45, 0.70])                   # couché au pied du lit
        v_sigma = 0.004                                        # respiration seulement -> invisible
    n = 18
    pts = centre + rng.uniform(-1, 1, (n, 3)) * np.array([0.30, 0.13, 0.18])
    v = rng.normal(0, v_sigma, n)
    garde = rng.random(n) < 0.85 * (1 - np.exp(-(np.abs(v) / 0.03) ** 2))
    return np.column_stack([pts[garde] + rng.normal(0, 0.04, (garde.sum(), 3)), v[garde]])


# ------------------------------------------------------------------ suivi de pistes (Kalman)
class Piste:
    _n = 0

    def __init__(self, c):
        Piste._n += 1
        self.id = Piste._n
        self.x = np.r_[c, np.zeros(3)]                         # position + vitesse
        self.P = np.eye(6) * 0.5
        self.vu, self.age, self.hist = 0, 0, []                # hist : (centre, étendue max, |v| moyen)

    F = np.block([[np.eye(3), np.eye(3)], [np.zeros((3, 3)), np.eye(3)]])    # dt = 1 s
    H = np.hstack([np.eye(3), np.zeros((3, 3))])
    Q, R = np.eye(6) * 0.02, np.eye(3) * 0.05

    def predire(self):
        self.x = self.F @ self.x
        self.x[3:] *= 0.5                                      # les mouvements s'amortissent
        self.P = self.F @ self.P @ self.F.T + self.Q
        self.age += 1

    def corriger(self, c):
        S = self.H @ self.P @ self.H.T + self.R
        K = self.P @ self.H.T @ np.linalg.inv(S)
        self.x = self.x + K @ (c - self.H @ self.x)
        self.P = (np.eye(6) - K @ self.H) @ self.P
        self.age = 0
        self.vu += 1

    def dans_le_lit(self):
        """Part des observations où le centre de la piste est au-dessus du lit (le patient y passe la nuit)."""
        if not self.hist:
            return 0.0
        c = np.vstack([h[0] for h in self.hist[-120:]])
        return float(((c[:, 0] > 0) & (c[:, 0] < 2.0) & (c[:, 1] > 0) & (c[:, 1] < 0.9)).mean())

    def classe(self):
        if self.vu < 5:
            return "?"
        h = np.array(self.hist[-60:], dtype=object)
        centres = np.vstack(h[:, 0])
        etendue = np.median(h[:, 1].astype(float))
        vit = np.median(h[:, 2].astype(float))
        if len(centres) >= 15 and centres.std(axis=0).max() < 0.15 and vit > 0.25:
            return "objet qui bouge"
        if etendue < 0.9:
            return "animal"
        return "personne"


def suivre(pistes, grappes, garde=1.0, vie=90):
    for p in pistes:
        p.predire()
    if grappes and pistes:
        # coût = distance + écart de TAILLE : un chien (petit) ne doit pas « reprendre » la piste d'une
        # personne devenue invisible, même s'il passe tout près du lit
        def taille(p):
            return float(np.median([h[1] for h in p.hist[-30:]])) if p.hist else None
        C = np.array([[np.linalg.norm(p.x[:3] - g["centre"])
                       + (abs(np.log(max(g["etendue"], 0.1) / max(taille(p), 0.1))) if taille(p) else 0)
                       for g in grappes] for p in pistes])
        lig, col = linear_sum_assignment(C)
        pris_p, pris_g = set(), set()
        for i, j in zip(lig, col):
            if C[i, j] < garde:
                pistes[i].corriger(grappes[j]["centre"])
                pistes[i].hist.append((grappes[j]["centre"], grappes[j]["etendue"], grappes[j]["vitesse"]))
                grappes[j]["piste"] = pistes[i]
                pris_p.add(i); pris_g.add(j)
    else:
        pris_g = set()
    for j, g in enumerate(grappes):
        if j not in pris_g:
            p = Piste(g["centre"]); p.hist.append((g["centre"], g["etendue"], g["vitesse"]))
            g["piste"] = p; pistes.append(p)
    # une piste invisible reste en vie 90 s : une personne immobile disparaît du nuage, pas de la chambre
    return [p for p in pistes if p.age <= vie]


def grapper(points, eps=0.25, min_pts=5):
    if len(points) < min_pts:
        return []
    lab = DBSCAN(eps=eps, min_samples=min_pts).fit_predict(points[:, :3])
    res = []
    for k in set(lab) - {-1}:
        q = points[lab == k]
        etendue = float((np.percentile(q[:, :3], 95, axis=0) - np.percentile(q[:, :3], 5, axis=0)).max())
        res.append({"pts": q, "centre": q[:, :3].mean(axis=0), "etendue": etendue,
                    "vitesse": float(np.abs(q[:, 3]).mean())})
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dossier")
    ap.add_argument("--sans-chien", action="store_true")
    ap.add_argument("--sans-ventilateur", action="store_true")
    ap.add_argument("--seuil", type=float, default=0.30)
    ap.add_argument("--visites", action="store_true", help="ajoute une 2e personne debout près du lit (2 visites)")
    ap.add_argument("--regle", choices=["pro", "domicile"], default="pro",
                    help="pro : pas d'alerte si un soignant est présent ; domicile : jamais d'inhibition")
    ap.add_argument("--video", default="suivi_3d.mp4")
    ap.add_argument("--sans-video", action="store_true")
    ap.add_argument("--debut", type=int, default=100)
    ap.add_argument("--fin", type=int, default=400)
    ap.add_argument("--vitesse", type=float, default=6)
    a = ap.parse_args()
    rng = np.random.default_rng(3)
    df, simulee, deb = charger(a.dossier)
    t_lev = deb.get("lever")
    ventilo, avec_chien = not a.sans_ventilateur, not a.sans_chien

    pistes, lignes, images = [], [], {}
    dernier_visiteur = -1e9       # un soignant ne disparaît pas d'une seconde à l'autre : on garde sa présence 10 s (compromis : 20 s inhibait 20 s APRÈS son départ)
    naif_prec = suivi_prec = 0
    for s, r in df.iterrows():
        pts = [trame(r.posture, r.ratio, s + k / FPS_RADAR, rng, ventilo)[0] for k in range(FPS_RADAR)]
        if avec_chien:
            pts += [chien(s + k / FPS_RADAR, rng) for k in range(FPS_RADAR)]
        if a.visites:
            pts += [visiteur(s + k / FPS_RADAR, rng) for k in range(FPS_RADAR)]
        P = np.vstack([p for p in pts if len(p)]) if any(len(p) for p in pts) else np.zeros((0, 4))
        P = P[dans_piece(P)] if len(P) else P
        # règle NAÏVE (étape 2) : la boîte sur tous les points
        h_naif = hors_boite(P[:, :3]) if len(P) >= 5 else 0
        naif = h_naif > a.seuil and naif_prec > a.seuil
        naif_prec = h_naif
        # SUIVI : grappes -> pistes -> classes
        grappes = grapper(P)
        pistes = suivre(pistes, grappes)
        perso = [g for g in grappes if g["piste"].classe() == "personne"]
        # LE PATIENT = la piste « personne » qui a passé le plus de temps dans le lit ; les autres = visiteurs
        pistes_perso = [p for p in pistes if p.classe() == "personne"]
        patient = max(pistes_perso, key=lambda p: p.dans_le_lit(), default=None)
        if patient is not None and patient.dans_le_lit() < 0.3:
            patient = None
        g_patient = [g for g in perso if g["piste"] is patient] or ([] if patient else perso)
        if any(p is not patient and p.age == 0 and p.dans_le_lit() < 0.3 for p in pistes_perso):
            dernier_visiteur = s
        visiteur_present = s - dernier_visiteur <= 10
        h_suivi = max((hors_boite(g["pts"][:, :3]) for g in g_patient), default=0.0)
        sort_brut = h_suivi > a.seuil and suivi_prec > a.seuil
        suivi_prec = h_suivi
        inhibe = sort_brut and visiteur_present and a.regle == "pro"
        sort = sort_brut and not inhibe
        classes = [p.classe() for p in pistes if p.age == 0]
        lignes.append({"t": s, "phase": r.phase, "chien_marche": any(x <= s < y for x, y in PROMENADES),
                       "n_grappes": len(grappes), "pistes_vivantes": len(pistes),
                       "personne_vue": "personne" in classes, "animal_vu": "animal" in classes,
                       "objet_vu": "objet qui bouge" in classes,
                       "sort_naif": naif, "sort_suivi": sort, "inhibe_soignant": inhibe,
                       "visite": any(x <= s < y for x, y in VISITES) if a.visites else False,
                       "visiteur_detecte": visiteur_present})
        if a.debut <= s <= a.fin:
            images[s] = (P, [(g["pts"], g["piste"].id, g["piste"].classe()) for g in grappes],
                         [(p.id, p.classe(), p.x[:3].copy(), p.age) for p in pistes])
    res = pd.DataFrame(lignes)
    res.to_csv(os.path.join(a.dossier, "suivi_resume.csv"), index=False)

    hors_lever = ~res.phase.isin(["lever", "pause", "debout", "assis_retour", "sol", "releve"])
    print(f"{'⚠ ' if simulee else ''}Radar SIMULÉ — posture {'SIMULÉE' if simulee else 'réelle'}, mouvement réel"
          f"{' + ventilateur' if ventilo else ''}{' + chien qui se promène' if avec_chien else ''}")
    print(f"\n{'':40s} {'boîte sur tous les points':>26s} {'boîte sur la piste personne':>28s}")
    print(f"{'« sort du lit » à tort (secondes)':40s} {int((res.sort_naif & hors_lever).sum()):>26d} "
          f"{int((res.sort_suivi & hors_lever).sum()):>28d}")
    for nom, col in (("naïf", "sort_naif"), ("suivi", "sort_suivi")):
        d = res[res[col] & (res.t >= (t_lev or 0) - 5)]
        if t_lev is not None and len(d):
            print(f"  lever détecté ({nom}) : {d.t.iloc[0] - t_lev:+.0f} s")
    print(f"\nPistes créées : {Piste._n}  |  secondes avec personne vue : {res.personne_vue.mean():.0%}"
          f"  |  avec animal vu : {res.animal_vu.mean():.0%}  |  avec objet qui bouge vu : {res.objet_vu.mean():.0%}")
    if avec_chien:
        cm = res[res.chien_marche]
        print(f"Quand le chien se promène : reconnu « animal » {cm.animal_vu.mean():.0%} des secondes")
    if a.visites:
        v = res[res.visite]
        print(f"\n2e personne (règle « {a.regle} ») : détectée comme visiteur {v.visiteur_detecte.mean():.0%} des secondes "
              f"de visite ; fausses détections de visiteur hors visite : {int((res.visiteur_detecte & ~res.visite).sum())} s")
        lev = res[res.phase == "lever"]
        print(f"Pendant le lever (soignant présent) : alerte « sort du lit » {int(lev.sort_suivi.sum())} s, "
              f"inhibée {int(lev.inhibe_soignant.sum())} s"
              + ("  -> mode pro : le soignant est là, pas d'alerte inutile" if a.regle == "pro"
                 else "  -> mode domicile : on alerte quand même (le proche ne surveille pas forcément)"))

    # ------------------------------------------------------------------ vidéo
    if a.sans_video:
        return
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.animation import FFMpegWriter
    COUL = {"personne": "#f5c242", "animal": "#4fc3f7", "objet qui bouge": "#b0b0b0", "?": "#ffffff"}
    fig = plt.figure(figsize=(12.8, 7.2), dpi=100)
    fig.patch.set_facecolor("#10151f")
    ax = fig.add_axes([0.0, 0.06, 0.66, 0.80], projection="3d")
    w = FFMpegWriter(fps=10, bitrate=3000)
    with w.saving(fig, os.path.join(a.dossier, a.video), dpi=100):
        t = float(a.debut)
        while t <= a.fin:
            s = int(t)
            if s not in images:
                t += a.vitesse / 10; continue
            P, gr, pis = images[s]
            ligne = res[res.t == s].iloc[0]
            ax.cla(); ax.set_facecolor("#10151f"); boite(ax)
            for pts, pid, cl in gr:
                ax.scatter(pts[:, 0], pts[:, 1], pts[:, 2], s=12, c=COUL[cl], depthshade=False)
            for pid, cl, c, age in pis:
                # étiquettes : pistes vues récemment ; seule la personne est affichée quand elle est invisible
                if cl != "?" and (age <= 2 or cl == "personne"):
                    ax.text(c[0], c[1], c[2] + 0.35, f"#{pid} {cl}" + (" (invisible)" if age > 0 else ""),
                            color=COUL[cl], fontsize=9)
            ax.set_xlim(-0.5, 2.5); ax.set_ylim(-0.6, 2.2); ax.set_zlim(0, 2.2)
            ax.view_init(elev=26, azim=-62)
            for axe in (ax.xaxis, ax.yaxis, ax.zaxis):
                axe.set_tick_params(colors="#556"); axe.set_ticklabels([])
            fig.texts.clear()
            fig.text(0.02, 0.94, "Regrouper, suivre, reconnaître : personne · animal · objet", color="white",
                     fontsize=17, weight="bold")
            fig.text(0.02, 0.90, "RADAR SIMULÉ" + (" — posture simulée" if simulee else "") + ", mouvement réel"
                     + (" · chien et ventilateur simulés" if avec_chien and ventilo else ""), color="#ffb347",
                     fontsize=11, weight="bold")
            fig.text(0.68, 0.80, "Règle sur tous les points :", color="white", fontsize=12)
            fig.text(0.68, 0.75, "SORT DU LIT" if ligne.sort_naif else "calme",
                     color="#d62728" if ligne.sort_naif else "#2e9e4f", fontsize=16, weight="bold")
            fig.text(0.68, 0.66, "Règle sur la piste « personne » :", color="white", fontsize=12)
            fig.text(0.68, 0.61, "SORT DU LIT" if ligne.sort_suivi else "calme",
                     color="#d62728" if ligne.sort_suivi else "#2e9e4f", fontsize=16, weight="bold")
            for k, (nom, x) in enumerate((("● personne", 0.68), ("● animal", 0.79), ("● objet qui bouge", 0.875))):
                fig.text(x, 0.48, nom, color=list(COUL.values())[k], fontsize=11)
            fig.text(0.68, 0.40, f"t = {s} s\nCe que je faisais : {ligne.phase}"
                     + ("\nLe chien se promène" if ligne.chien_marche else ""), color="#99a", fontsize=11, va="top")
            w.grab_frame()
            t += a.vitesse / 10
    print(f"Vidéo : {os.path.join(a.dossier, a.video)}  |  Résumé : suivi_resume.csv")


if __name__ == "__main__":
    main()
