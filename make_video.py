"""Vidéo de démo (sans rien filmer) : rejoue une VRAIE session enregistrée à travers toute la chaîne.

Usage : python make_video.py data/session_20261204_011649 [--sortie demo.mp4] [--vitesse 8]
Nécessite ffmpeg.
"""
import argparse
import json
import textwrap

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.animation import FFMpegWriter
from matplotlib.patches import FancyBboxPatch

from alerte import composer
from contexte import charger_profil
from fusion import analyser, baseline_tapis, evaluer
from indices import indices_session
from interaction import message

COUL = {0: "#2e9e4f", 1: "#e6a700", 2: "#ee6a1c", 3: "#d62728"}
NOMS = {0: "CALME", 1: "AGITATION EN HAUSSE", 2: "AGITATION FORTE", 3: "LEVER PROBABLE"}
ACTION = {0: "Surveillance silencieuse.\nRien n'est enregistré : ni image, ni son.",
          1: "Message apaisant diffusé\n+ pré-alerte discrète à l'aidant",
          2: "Message apaisant\n+ alerte à l'aidant",
          3: "« Restez assis, quelqu'un arrive »\n+ alerte à tous les contacts"}
PHASE_FR = {"calme": "allongée, calme", "agitation_legere": "petits mouvements", "agitation_forte": "se retourne",
            "lever": "s'assoit au bord", "pause": "se rallonge", "silence": "silence", "parole_forte": "parle fort",
            "toux": "tousse", "phrases_sans_mot": "parle", "parole_normale": "parle", "silence_fin": "silence"}


def carte(fig, titre, corps, sous=None):
    fig.clf()
    fig.patch.set_facecolor("#0f1b2d")
    fig.text(0.5, 0.80, titre, ha="center", va="center", fontsize=30, color="white", weight="bold")
    fig.text(0.5, 0.50, corps, ha="center", va="center", fontsize=17, color="#dfe8f5", linespacing=1.6)
    if sous:
        fig.text(0.5, 0.12, sous, ha="center", va="center", fontsize=12, color="#8fa6c4", style="italic")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dossier")
    ap.add_argument("--sortie", default="demo_nuit.mp4")
    ap.add_argument("--vitesse", type=float, default=8)
    ap.add_argument("--fin_s", type=float, default=470)
    ap.add_argument("--fps", type=int, default=10)
    a = ap.parse_args()
    cfg = json.load(open("config.json", encoding="utf-8"))
    df, phases, t0 = indices_session(a.dossier, cfg["periode_s"])
    out = analyser(df, cfg)
    res = evaluer(out, phases, t0, cfg, baseline_tapis(df, cfg))
    p_dom = charger_profil(cfg, "domicile")
    p_pro = charger_profil(cfg, "pro", "P006", True)

    fig = plt.figure(figsize=(12.8, 7.2), dpi=100)
    w = FFMpegWriter(fps=a.fps, bitrate=3000)
    with w.saving(fig, a.sortie, dpi=100):
        # --- intro
        carte(fig, "Prévenir la chute avant le lever",
              "Repérer l'agitation nocturne AVANT que la personne se lève\n"
              "3 capteurs sans caméra : accéléromètre sous le matelas · radar · micro (sans enregistrement)\n"
              "→ apaiser la personne  → prévenir la bonne personne",
              "Données réelles enregistrées la nuit dernière, rejouées en accéléré")
        for _ in range(int(5 * a.fps)):
            w.grab_frame()

        # --- rejeu
        fig.clf(); fig.patch.set_facecolor("white")
        gs = fig.add_gridspec(4, 3, left=0.06, right=0.98, top=0.90, bottom=0.07, hspace=0.35, wspace=0.25)
        axs = [fig.add_subplot(gs[i, 0:2]) for i in range(4)]
        xmax = a.fin_s
        series = [("z_accel", "Accéléromètre (sous le matelas)", "#1f77b4"),
                  ("z_radar", "Radar (simulé par webcam, aucune image gardée)", "#ff7f0e")]
        lignes = []
        for ax, (c, titre, col) in zip(axs[:2], series):
            ax.set_xlim(0, xmax); ax.set_ylim(-4, 25); ax.set_title(titre, fontsize=10, loc="left")
            ax.axhline(0, color="#bbb", lw=0.8)
            lignes.append(ax.plot([], [], color=col, lw=1.5)[0])
        axs[2].set_xlim(0, xmax); axs[2].set_ylim(-100, -20)
        axs[2].set_title("Micro : niveau sonore seulement (aucun son conservé)", fontsize=10, loc="left")
        l_mic = axs[2].plot([], [], color="#6a51a3", lw=1.5)[0]
        axs[3].set_xlim(0, xmax); axs[3].set_ylim(-1, 9)
        axs[3].set_title("Carte de contrôle EWMA (dérive par rapport à la personne elle-même)", fontsize=10, loc="left")
        axs[3].axhline(out.attrs["limite_ewma"], color="purple", ls="--", lw=1)
        axs[3].text(xmax * 0.99, out.attrs["limite_ewma"] + 0.3, "limite", color="purple", fontsize=8, ha="right")
        l_ewma = axs[3].plot([], [], color="purple", lw=2)[0]
        axs[3].set_xlabel("secondes")
        for ax in axs:
            ax.tick_params(labelsize=8)
            for d, f, nom in phases:
                if d - t0 < xmax and "agitation" in nom or nom == "lever":
                    ax.axvspan(d - t0, f - t0, color="#fde0c5" if nom != "lever" else "#f6c1c1", alpha=0.5, lw=0)
        curseurs = [ax.axvline(0, color="k", lw=1) for ax in axs]
        fig.text(0.06, 0.95, "Démo — vraie session rejouée", fontsize=16, weight="bold")
        ax_r = fig.add_subplot(gs[:, 2]); ax_r.axis("off")
        boite = FancyBboxPatch((0.02, 0.70), 0.96, 0.22, boxstyle="round,pad=0.02", color=COUL[0], transform=ax_r.transAxes)
        ax_r.add_patch(boite)
        t_etat = ax_r.text(0.5, 0.81, "", ha="center", va="center", fontsize=17, color="white", weight="bold", transform=ax_r.transAxes)
        t_verite = ax_r.text(0.02, 0.64, "", fontsize=10, color="#555", transform=ax_r.transAxes)
        t_action = ax_r.text(0.02, 0.56, "", fontsize=11, weight="bold", transform=ax_r.transAxes, va="top")
        t_msg = ax_r.text(0.02, 0.40, "", fontsize=10, style="italic", color="#1a4f8a", transform=ax_r.transAxes, va="top")
        t_son = ax_r.text(0.02, 0.10, "", fontsize=10, color="#6a51a3", transform=ax_r.transAxes)
        t_avance = ax_r.text(0.02, 0.03, "", fontsize=10, color="#d62728", weight="bold", transform=ax_r.transAxes)
        t_lev = next((d - t0 for d, f, n in phases if n == "lever"), None)
        premiere = out[(out.niveau >= 1)].t.min()
        pas = a.vitesse / a.fps
        t, dernier_msg = 0.0, ""
        while t <= xmax:
            v = out[out.t <= t]
            for l, c in zip(lignes, ("z_accel", "z_radar")):
                l.set_data(v.t, v[c].clip(-4, 25))
            l_mic.set_data(v.t, v["micro_db_max"])
            l_ewma.set_data(v.t, v["ewma"].clip(-1, 9))
            for c in curseurs:
                c.set_xdata([t, t])
            r = v.iloc[-1] if len(v) else out.iloc[0]
            n = int(r.niveau)
            boite.set_color(COUL[n]); t_etat.set_text(NOMS[n])
            t_verite.set_text(f"Ce que je faisais vraiment : {PHASE_FR.get(str(r.phase).split(':')[0], 'dit un mot test')}")
            t_action.set_text(ACTION[n])
            if n > 0:
                dernier_msg = message(n, p_dom)
            t_msg.set_text("\n".join(textwrap.wrap("Voix : « " + dernier_msg + " »", 42)) if n > 0 else "")
            son = r.get("son") or "silence"
            t_son.set_text("Micro : parole entendue → ce n'est PAS de l'agitation" if r.get("parole")
                           else f"Micro : {son.replace('_', ' ')}")
            if t_lev and t >= premiere:
                t_avance.set_text(f"Alerte {t_lev - premiere:.0f} s AVANT qu'elle ne s'assoie")
            w.grab_frame()
            t += pas
        for _ in range(int(2 * a.fps)):
            w.grab_frame()

        # --- 2 modes
        fig.clf(); fig.patch.set_facecolor("white")
        fig.text(0.5, 0.93, "Un boîtier, deux modes : le même signal, deux alertes", ha="center", fontsize=20, weight="bold")
        al_dom = composer(1, 20, None, p_dom)
        al_pro = composer(1, 20, None, p_pro)
        for x, titre, txt, col in ((0.04, "Mode DOMICILE (aidant) — produit non médical", al_dom, "#2e9e4f"),
                                   (0.52, "Mode HAD / hôpital (dossier patient) + module clinique V2", al_pro, "#1a4f8a")):
            fig.text(x, 0.84, titre, fontsize=12, weight="bold", color=col)
            fig.text(x, 0.79, "\n".join("\n".join(textwrap.wrap(l, 58)) for l in txt.split("\n")),
                     fontsize=10.5, va="top", family="DejaVu Sans", linespacing=1.4)
        fig.text(0.5, 0.06, "Patient P006 du jeu de données fictif du hackathon · module V2 = démonstration, à valider cliniquement",
                 ha="center", fontsize=10, color="#666", style="italic")
        for _ in range(int(10 * a.fps)):
            w.grab_frame()

        # --- mesures
        carte(fig, "Ce qu'on a mesuré",
              f"Session réelle (10 min) : alerte {res.get('avance_sur_le_lever_s', '?'):.0f} s avant de s'asseoir · "
              f"0 fausse alerte au calme\n"
              f"Pendant la parole : {res['fausses_alertes_parole']} fausse alerte grâce au micro "
              f"(sans micro : ~33)\n"
              f"Tapis naïf sur la même session : {res['tapis_naif_fausses_alertes']} fausses alertes  vs  système : {res['systeme_fausses_alertes']}\n"
              "Nuits simulées à partir de ces mesures : ~0,4 fausse alerte/nuit (tapis ~12), alerte ~24 min avant le lever",
              "Prototype : 1 personne, 1 session — chiffres indicatifs, à confirmer en conditions réelles")
        for _ in range(int(10 * a.fps)):
            w.grab_frame()
    print(f"Vidéo : {a.sortie}")


if __name__ == "__main__":
    main()
