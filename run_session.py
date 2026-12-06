"""Rejoue une session enregistrée à travers toute la chaîne :
indices -> fusion + cartes de contrôle -> niveaux -> interaction + alerte -> rapport.

Usage :
  python run_session.py data/session_20261204_011649                       (mode domicile)
  python run_session.py data/session_20261204_011649 --mode pro --patient P006 --v2
  python run_session.py data/session_... --parler       (dit vraiment les messages, voix Windows)
  python run_session.py data/session_... --sans micro   (simule un refus de consentement au micro)
"""
import argparse
import json
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from alerte import composer, destinataires, envoyer
from contexte import charger_profil
from fusion import analyser, baseline_tapis, evaluer
from indices import indices_session
from interaction import Voix, choisir_message, choisir_modalite, question_dialogue


def evenements(out, profil, cfg, voix=None, verbeux=True, llm_modele=None):
    """Transforme la suite des niveaux en actions (message + alerte), avec délai anti-répétition."""
    evts, prec, debut_niv, dernier_msg, premier = [], 0, None, {}, True
    delai = cfg["detection"]["delai_min_entre_alertes_s"]
    for _, r in out.iterrows():
        n = int(r.niveau)
        if n > 0 and prec == 0:
            debut_niv = r.t
        if n > prec or (n > 0 and r.t - dernier_msg.get(n, -1e9) >= delai and n == prec and r.t - debut_niv >= delai):
            ident, txt_voix, txt_ecran = choisir_message(n, profil, cfg.get("langue", "fr"), premier); premier = False
            txt = txt_voix or txt_ecran
            mod = choisir_modalite(profil)
            alerte = composer(n, r.t - (debut_niv or r.t), r.get("son"), profil, bool(r.get("lever_confirme", True)))
            source = "modèle"
            if llm_modele and profil["mode"] == "pro":
                from llm import generer, texte_alerte
                res, source = generer(profil, n, r.t - (debut_niv or r.t), r.get("son"), llm_modele)
                if res:   # le message au patient reste le message modèle ; le LLM n'aide que pour l'alerte
                    alerte = texte_alerte(alerte.split("\n")[0], res, profil)
            dest = destinataires(n, profil)
            if verbeux:
                print(f"\nt = {r.t:5.0f} s  niveau {n} ({r.niveau_nom})  [phase réelle : {r.phase}]"
                      + (f"  [texte : {source}]" if llm_modele else ""))
                print(f"   [message : {ident}]")
                if mod == "voix":
                    (voix.dire(txt, mod) if voix else print(f"   🔊 « {txt} »"))
                else:
                    print(f"   💡 veilleuse + écran du boîtier : « {txt_ecran} » (pas de voix : patient sourd)")
                if n >= 3:
                    print(f"   ❓ « {question_dialogue(profil)} »  (réponse attendue : oui / non / toilettes)")
                envoyer(alerte, dest, cfg.get("ntfy_topic", "") if n >= 2 else "", n)
            evts.append({"t": float(r.t), "niveau": n, "nom": r.niveau_nom, "phase": r.phase, "message_id": ident,
                         "message": txt, "modalite": mod, "alerte": alerte,
                         "destinataires": [c["nom"] for c in dest]})
            dernier_msg[n] = r.t
        prec = n
    return evts


def figure(out, phases, t0, chemin, titre):
    fig, ax = plt.subplots(3, 1, figsize=(14, 8), sharex=True, gridspec_kw={"height_ratios": [2, 2, 1]})
    for c, col in (("z_accel", "#1f77b4"), ("z_radar", "#ff7f0e")):
        if c in out:
            ax[0].plot(out.t, out[c].clip(-5, 25), lw=1, label=c.replace("z_", ""), color=col)
    ax[0].plot(out.t, out.score.clip(-5, 25), lw=2, color="k", label="score fusionné")
    ax[0].set_ylabel("écart à la référence\n(unités robustes)"); ax[0].legend(loc="upper right", fontsize=8)
    ax[1].plot(out.t, out.ewma, color="purple", lw=2, label="EWMA")
    ax[1].axhline(out.attrs["limite_ewma"], color="purple", ls="--", lw=1, label="limite EWMA")
    ax[1].plot(out.t, out.cusum / out.attrs["cusum_h"], color="green", lw=1, label="CUSUM / h")
    ax[1].axhline(1, color="green", ls=":", lw=1)
    ax[1].set_ylabel("cartes de contrôle"); ax[1].legend(loc="upper right", fontsize=8)
    couleurs = {0: "#2ca02c", 1: "#ffbf00", 2: "#ff7f0e", 3: "#d62728"}
    ax[2].bar(out.t, out.niveau, width=5, color=[couleurs[n] for n in out.niveau])
    if "parole" in out:
        ax[2].scatter(out.t[out.parole], [3.4] * int(out.parole.sum()), marker="|", color="steelblue", label="parole entendue")
        ax[2].legend(loc="upper right", fontsize=8)
    ax[2].set_yticks([0, 1, 2, 3]); ax[2].set_yticklabels(["calme", "hausse", "forte", "lever"])
    ax[2].set_xlabel("secondes")
    for d, f, nom in phases:
        for a in ax:
            a.axvspan(d - t0, f - t0, color="#f0f0f0" if nom.startswith(("calme", "silence")) else "#fde0c5"
                      if "agitation" in nom else "#f4b6b6" if nom == "lever" else "#dceaf7", alpha=0.5, lw=0)
        ax[0].text((d + f) / 2 - t0, 1.01, nom.replace("mot:", ""), rotation=60, fontsize=7,
                   transform=ax[0].get_xaxis_transform(), ha="center", va="bottom")
    ax[1].axvline(cfg_phase1, color="grey", ls=":", lw=1)
    fig.suptitle(titre, y=0.995); fig.tight_layout(); fig.savefig(chemin, dpi=110); plt.close(fig)


cfg_phase1 = 60


def main():
    global cfg_phase1
    ap = argparse.ArgumentParser()
    ap.add_argument("dossier")
    ap.add_argument("--mode", choices=["domicile", "pro"])
    ap.add_argument("--patient")
    ap.add_argument("--v2", action="store_true", help="active le module clinique V2 (démonstration)")
    ap.add_argument("--sans", nargs="*", default=[], help="capteurs refusés : accel radar micro")
    ap.add_argument("--parler", action="store_true")
    ap.add_argument("--langue", choices=["fr", "en"], help="langue des messages (défaut : config.json, sinon fr)")
    ap.add_argument("--llm", nargs="?", const="qwen2.5:3b", default=None,
                    help="mode pro : le LLM local (Ollama), bridé, propose les actions de l'alerte (défaut qwen2.5:3b)")
    a = ap.parse_args()
    cfg = json.load(open("config.json", encoding="utf-8"))
    cfg_phase1 = cfg["phase1_s"]
    if a.langue:
        cfg["langue"] = a.langue
    consent = {k: (k not in a.sans) for k in ("accel", "radar", "micro", "posture")}

    df, phases, t0 = indices_session(a.dossier, cfg["periode_s"], consent)
    out = analyser(df, cfg)
    sim = " — POSTURE SIMULÉE" if df.attrs.get("posture_simulee") else ""
    if sim:
        print("⚠ Posture SIMULÉE (posture_simulee.jsonl) : en attente d'un vrai enregistrement")
    profil = charger_profil(cfg, a.mode, a.patient, a.v2 or None)
    print(f"=== Mode {profil['mode']}  patient {profil['id']}  capteurs {[k for k, v in consent.items() if v]} ===")
    from contexte import avertissement_animal
    if avertissement_animal(profil, consent):
        print(avertissement_animal(profil, consent))
    evts = evenements(out, profil, cfg, Voix(a.parler, cfg.get("langue", "fr")) if a.parler else None, llm_modele=a.llm)

    res = evaluer(out, phases, t0, cfg, baseline_tapis(df, cfg) if consent["accel"] else None)
    suffixe = f"{profil['mode']}_{profil['id']}" + ("_postureSIM" if sim else "") + ("_v2" if a.v2 else "") + ("_sans_" + "_".join(a.sans) if a.sans else "")
    with open(os.path.join(a.dossier, f"evenements_{suffixe}.jsonl"), "w", encoding="utf-8") as f:
        for e in evts:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")
    out.to_csv(os.path.join(a.dossier, f"decision_{suffixe}.csv"), index=False)
    figure(out, phases, t0, os.path.join(a.dossier, f"decision_{suffixe}.png"),
           f"{os.path.basename(a.dossier)} — mode {profil['mode']} — avance sur le lever : "
           f"{res.get('avance_sur_le_lever_s', '?')} s{sim}")
    print("\n=== MESURES ===")
    for k, v in res.items():
        print(f"  {k:52s} {v}")
    print(f"\nFichiers : decision_{suffixe}.png / .csv, evenements_{suffixe}.jsonl")


if __name__ == "__main__":
    main()
