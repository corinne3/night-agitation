"""TÂCHE 6 — INTERFACE (Streamlit), 4 onglets :
  1. Soignant / aidant : la nuit en un coup d'œil (niveaux, messages dits, alertes envoyées, Hendrich II en mode pro)
  2. Boîtier           : ce que voit et entend la personne (message selon le niveau, veilleuse selon la lumière, test chute)
  3. Administration    : mode, consentements, micro, langue, profil, contacts, seuils -> enregistrés dans config.json
  4. Rejeu             : la session pas à pas (curseur ou lecture automatique)

Installation : pip install streamlit
Lancement    : streamlit run interface.py         (s'ouvre dans le navigateur, http://localhost:8501)

Règles respectées :
- rien n'est envoyé sur ntfy pendant un rejeu ; seul le bouton « alerte de TEST » envoie, avec un texte SANS donnée de santé ;
- tout ce qui est simulé est marqué « SIMULÉ » (posture, radar = webcam) ;
- config.json est sauvegardé en config.json.bak avant chaque modification.
"""
import glob
import json
import os
import shutil
import time

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
import streamlit as st

from alerte import envoyer
from contexte import charger_profil
from fusion import analyser, baseline_tapis, evaluer
from indices import indices_session
from interaction import CATALOGUE, Voix, choisir_message, choisir_modalite
from lumiere import SEUIL_NUIT_LUX, mode_lumiere
from run_session import evenements
from triage import decider

CONFIG = "config.json"
COULEURS = {0: "#2ca02c", 1: "#e0a800", 2: "#ff7f0e", 3: "#d62728"}
NOMS_NIV = {0: "calme", 1: "agitation qui monte", 2: "agitation forte", 3: "lever / risque de chute"}


# ------------------------------------------------------------------ données
def lire_config():
    with open(CONFIG, encoding="utf-8") as f:
        return json.load(f)


def ecrire_config(cfg):
    if os.path.exists(CONFIG):
        shutil.copy(CONFIG, CONFIG + ".bak")
    with open(CONFIG, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)


@st.cache_data(show_spinner="Analyse de la session...")
def calculer(dossier, cfg_json, mode, patient, consent_json):
    """Toute la chaîne, sans parler ni envoyer : indices -> fusion -> niveaux -> messages et alertes."""
    cfg, consent = json.loads(cfg_json), json.loads(consent_json)
    df, phases, t0 = indices_session(dossier, cfg["periode_s"], consent)
    out = analyser(df, cfg)
    profil = charger_profil(cfg, mode, patient)
    evts = evenements(out, profil, cfg, voix=None, verbeux=False)     # verbeux=False : aucun envoi ntfy
    mesures = evaluer(out, phases, t0, cfg, baseline_tapis(df, cfg) if consent.get("accel") else None)
    return out, phases, t0, profil, evts, mesures, bool(df.attrs.get("posture_simulee"))


@st.cache_data(show_spinner="Simulation de 30 nuits (habitudes de lever)...")
def habitudes_simulees(dossier, cfg_json, n_nuits=30):
    """Nuits SIMULÉES (personne fictive qui se lève vers 3 h) -> créneaux habituels appris pour la nuit prochaine."""
    from habitudes import PREAVIS_S, REGLAGE, creneaux, evaluer as eval_hab, simuler_nuits
    from simulateur import banque
    cfg = json.loads(cfg_json)
    df, _, _ = indices_session(dossier, cfg["periode_s"], {k: True for k in ("accel", "radar", "micro", "posture")})
    nuits = simuler_nuits(banque(df), cfg, n_nuits, 0)
    R = eval_hab(nuits, REGLAGE["seuil"], REGLAGE["voisinage_min"], REGLAGE["historique_nuits"])
    passe = [n["t_lever"] for n in nuits][-REGLAGE["historique_nuits"]:]
    cr = creneaux([x for x in passe if x is not None], len(passe), REGLAGE["seuil"], REGLAGE["voisinage_min"] * 60)
    return R, [n["t_lever"] for n in nuits], cr, PREAVIS_S


@st.cache_data
def patients(fichier):
    return pd.read_excel(fichier).fillna("")


def graphique(out, phases, t0, curseur=None):
    fig, ax = plt.subplots(2, 1, figsize=(11, 4.6), sharex=True, gridspec_kw={"height_ratios": [2, 1]})
    for c, col, nom in (("z_accel", "#1f77b4", "accéléro (tapis)"), ("z_radar", "#ff7f0e", "radar (SIMULÉ : webcam)")):
        if c in out and out[c].notna().any():
            ax[0].plot(out.t, out[c].clip(-5, 25), lw=1, color=col, label=nom)
    ax[0].plot(out.t, out.score.clip(-5, 25), lw=2, color="k", label="score fusionné")
    ax[0].plot(out.t, out.ewma, lw=1.5, color="purple", label="EWMA")
    ax[0].axhline(out.attrs["limite_ewma"], color="purple", ls="--", lw=1)
    ax[0].set_ylabel("écart à la\nréférence"); ax[0].legend(fontsize=7, loc="upper left")
    ax[1].bar(out.t, out.niveau, width=5, color=[COULEURS[int(n)] for n in out.niveau])
    ax[1].set_yticks([0, 1, 2, 3]); ax[1].set_yticklabels(["calme", "monte", "forte", "lever"], fontsize=8)
    ax[1].set_xlabel("secondes depuis le début")
    for d, f, nom in phases:
        for a in ax:
            a.axvspan(d - t0, f - t0, alpha=0.25, lw=0, color="#f4b6b6" if nom == "lever" else
                      "#fde0c5" if "agitation" in nom else "#eeeeee" if nom.startswith(("calme", "silence")) else "#dceaf7")
    if curseur is not None:
        for a in ax:
            a.axvline(curseur, color="red", lw=2)
    fig.tight_layout()
    return fig


def carte_niveau(n, texte="", petit=False):
    taille = "1.1rem" if petit else "1.6rem"
    st.markdown(f"<div style='background:{COULEURS[n]};color:white;padding:14px 18px;border-radius:12px;"
                f"font-size:{taille};font-weight:600'>Niveau {n} — {NOMS_NIV[n]}"
                + (f"<div style='font-weight:400;font-size:1rem;margin-top:6px'>{texte}</div>" if texte else "")
                + "</div>", unsafe_allow_html=True)


# ------------------------------------------------------------------ page
st.set_page_config(page_title="Night agitation", page_icon="🌙", layout="wide")
cfg = lire_config()

with st.sidebar:
    st.header("🌙 Night agitation")
    sessions = sorted(glob.glob(os.path.join("data", "session_*")))
    if not sessions:
        st.error("Aucune session dans data/ (lance d'abord protocole.py)"); st.stop()
    dossier = st.selectbox("Session enregistrée", sessions, index=len(sessions) - 1, format_func=os.path.basename)
    mode = st.radio("Mode", ["domicile", "pro"], index=0 if cfg["mode"] == "domicile" else 1, horizontal=True)
    patient = None
    if mode == "pro":
        P = patients(cfg["pro"]["fichier_patients"])
        ids = P["ID patient"].tolist()
        patient = st.selectbox("Patient (fictif)", ids, index=ids.index(cfg["pro"]["patient_id"])
                               if cfg["pro"]["patient_id"] in ids else 0)
    st.caption("Capteurs utilisés (consentements de config.json, modifiables dans Administration) :")
    consent = {k: bool(cfg["consentements"].get(k, True)) for k in ("accel", "radar", "micro")}
    consent["posture"] = st.checkbox("posture (SIMULÉE tant qu'il n'y a pas de vrai enregistrement)", True)
    st.write(" · ".join(k for k, v in consent.items() if v) or "aucun")

out, phases, t0, profil, evts, mesures, posture_sim = calculer(
    dossier, json.dumps(cfg), mode, patient, json.dumps(consent))
from contexte import avertissement_animal
if avertissement_animal(profil, consent):
    st.error(avertissement_animal(profil, consent))
if posture_sim:
    st.warning("⚠ Posture SIMULÉE (posture_simulee.jsonl) — en attente d'un vrai enregistrement. "
               "Le radar est SIMULÉ par la webcam (seulement une énergie de mouvement, aucune image gardée).")

t1, t2, t3, t4 = st.tabs(["👩‍⚕️ Soignant / aidant", "📟 Boîtier", "⚙️ Administration", "⏯ Rejeu"])

# ------------------------------------------------------------------ 1. soignant / aidant
with t1:
    qui = profil["prenom"] or profil["id"]
    st.subheader(f"Nuit de {qui}" + (f" — lit {profil.get('lit')}" if profil.get("lit") else ""))
    n_max = int(out.niveau.max())
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Niveau maximal", f"{n_max} — {NOMS_NIV[n_max]}")
    c2.metric("Alertes envoyées (niveau ≥ 2)", sum(e["niveau"] >= 2 for e in evts))
    c3.metric("Avance sur le lever", f"{mesures.get('avance_sur_le_lever_s', '?')} s")
    c4.metric("Fausses alertes (calme / parole)",
              f"{mesures.get('fausses_alertes_calme', '?')} / {mesures.get('fausses_alertes_parole', '?')}")
    st.pyplot(graphique(out, phases, t0))
    st.markdown("**Ce qui s'est passé**")
    if evts:
        E = pd.DataFrame(evts)
        E["heure"] = E.t.map(lambda s: f"{int(s // 60):02d}:{int(s % 60):02d}")
        st.dataframe(E[["heure", "niveau", "nom", "message_id", "message", "destinataires", "phase"]]
                     .rename(columns={"phase": "phase réelle (protocole)"}), hide_index=True, use_container_width=True)
        with st.expander("Texte exact des alertes"):
            for e in evts:
                if e["niveau"] >= 2:
                    st.code(e["alerte"], language=None)
    else:
        st.success("Nuit calme : aucun message, aucune alerte.")
    with st.expander("🕒 Habitudes de lever — prévenir AVANT l'heure habituelle (SIMULÉ)"):
        st.caption("Personne FICTIVE (lever vers 3 h ± 20 min, 3 nuits sur 4), nuits construites à partir de ta session. "
                   "Le système ne garde que les heures de lever : ni son, ni image.")
        from habitudes import heure
        R_h, levers, cr, preavis = habitudes_simulees(dossier, json.dumps(cfg))
        if cr:
            for d0, f0 in cr:
                st.markdown(f"**Créneau habituel : {heure(d0)} – {heure(f0)}** → pré-alerte à **{heure(max(d0 - preavis, 0))}** "
                            "(domicile : rappel à l'aidant ; HAD : passage ou toilettes accompagnées planifiés)")
        else:
            st.info("Aucun créneau net : les levers sont trop dispersés pour prévenir à l'avance.")
        fig_h, ax_h = plt.subplots(figsize=(9, 2.2))
        h = [(23 + t / 3600) % 24 for t in levers if t is not None]
        ax_h.hist([x if x >= 12 else x + 24 for x in h], bins=[23 + k / 6 for k in range(0, 49)], color="#4c78a8")
        for d0, f0 in cr:
            ax_h.axvspan(23 + d0 / 3600, 23 + f0 / 3600, color="orange", alpha=0.3)
        ax_h.set_xticks(range(23, 32)); ax_h.set_xticklabels([f"{k % 24:02d}h" for k in range(23, 32)])
        ax_h.set_ylabel("levers"); ax_h.set_title(f"Heures de lever sur {len(levers)} nuits SIMULÉES", fontsize=9)
        fig_h.tight_layout(); st.pyplot(fig_h); plt.close(fig_h)
    if mode == "pro":
        from hendrich import score
        ligne = P[P["ID patient"] == patient].iloc[0]
        total, items, src = score(ligne)
        st.markdown(f"**Hendrich II : {total}** — {'🔴 RISQUE ÉLEVÉ (≥ 5)' if total >= 5 else 'risque non élevé'}  "
                    f"· Get Up & Go {src}")
        st.caption("Score MINIMUM : sexe et dépression non renseignés dans le tableau fictif. Hendrich II est sous licence.")
        st.dataframe(pd.DataFrame(items.items(), columns=["item", "points"]), hide_index=True)
        if profil.get("traitements_affiches"):
            st.caption(f"Traitements (affichés, non interprétés — V1) : {profil['traitements_affiches']}")

    # --- habitudes de lever (horizon : des dizaines de minutes) ---
    st.markdown("**Habitudes de lever — SIMULÉ** (personne fictive, `python habitudes.py data\\session_X`)")
    f_hab = os.path.join("resultats", "habitudes_SIMULE.csv")
    if not os.path.exists(f_hab):
        st.info("Pas encore de résultat : lance `python habitudes.py data\\session_20261204_011649`.")
    else:
        H = pd.read_csv(f_hab)
        dernier = H["créneaux appris"].iloc[-1]
        st.write(f"Créneau habituel appris (dernière nuit) : **{dernier}** → pré-alerte 15 min avant, "
                 "à l'aidant (domicile) ou pour planifier un passage (HAD / hôpital)")
        en_min = lambda hhmm: (int(hhmm[:2]) * 60 + int(hhmm[3:5]) - 23 * 60) % (24 * 60)   # minutes depuis 23 h
        fig, ax = plt.subplots(figsize=(11, 2.8))
        for _, r in H.iterrows():
            c = str(r["créneaux appris"])
            for morceau in c.split(", "):
                if len(morceau) == 11 and morceau[2] == ":":
                    d, f = en_min(morceau[:5]), en_min(morceau[6:])
                    ax.bar(r.nuit, f - d, bottom=d, width=1.0, color="#cfe3f7", lw=0)
        L = H[H.lever != "—"]
        for brusque, coul, nom in ((False, "#1f77b4", "lever précédé d'agitation"), (True, "#d62728", "lever BRUSQUE")):
            X = L[L.brusque.astype(str) == str(brusque)]
            ax.scatter(X.nuit, X.lever.map(en_min), s=16, color=coul, label=nom, zorder=3)
        ax.set_yticks(range(0, 8 * 60 + 1, 60)); ax.set_yticklabels([f"{(23 + h) % 24:02d}:00" for h in range(9)])
        ax.set_ylim(120, 330); ax.set_xlabel("nuit"); ax.legend(fontsize=7, loc="upper right")
        ax.set_title("bleu clair : créneau appris (nuits précédentes seulement)", fontsize=8)
        fig.tight_layout(); st.pyplot(fig); plt.close(fig)
        A = H[H.apres_apprentissage & (H.lever != "—")]
        S = A[A.brusque.astype(str) == "True"]
        if len(S):
            st.caption(f"Levers brusques prévenus ≥ 5 min avant : {(S['avance combinée (min)'] >= 5).mean():.0%} "
                       f"({len(S)} levers) · pré-alertes inutiles : "
                       f"{H[H.apres_apprentissage]['pré-alertes inutiles'].sum() / H.apres_apprentissage.sum():.2f} par nuit")

# ------------------------------------------------------------------ 2. boîtier
with t2:
    st.subheader("Ce que la personne voit et entend")
    g, d = st.columns([1, 1])
    with g:
        niv = st.select_slider("Niveau détecté", options=[0, 1, 2, 3], value=2,
                               format_func=lambda n: f"{n} — {NOMS_NIV[n]}")
        chute = st.checkbox("Chute détectée")
        langue = st.radio("Langue", ["fr", "en"], horizontal=True, index=0 if cfg.get("langue", "fr") == "fr" else 1)
        lux = st.slider("Lumière dans la chambre (lux)", 0, 500, 2)
        heure = st.slider("Heure", 0, 23, 3)
    mode_l, reglages = mode_lumiere(lux, heure)
    ident, voix_txt, ecran_txt = choisir_message(niv, profil, langue, chute=chute) if (niv or chute) else (None, None, None)
    with d:
        fond = "#1b1b1b" if mode_l == "nuit" else "#f4f4f4"
        txt = "#ffd27a" if mode_l == "nuit" else "#222"
        st.markdown(f"<div style='background:{fond};color:{txt};padding:26px;border-radius:18px;min-height:170px;"
                    f"font-size:1.5rem;line-height:1.35'>{ecran_txt or '…'}</div>", unsafe_allow_html=True)
        st.caption(f"Message : {ident or 'aucun (calme)'} · modalité : {choisir_modalite(profil)} · "
                   f"lumière : {mode_l} (seuil nuit {SEUIL_NUIT_LUX:.0f} lux) · veilleuse {reglages['veilleuse']} · "
                   f"volume {reglages['volume']}")
        if voix_txt:
            st.write(f"🔊 « {voix_txt} »")
            if st.button("Dire avec la voix du PC"):
                try:
                    Voix(True, langue).dire(voix_txt)
                except Exception as e:
                    st.error(f"Voix indisponible : {e}")
        elif ident:
            st.write("💡 Pas de voix : patient sourd -> écran + veilleuse")
    if chute:
        st.markdown("**Vérification 15 s après la chute** (micro ouvert 15 s, mots-clés seulement, rien d'enregistré)")
        rep = st.radio("Réponse simulée", ["silence", "oui", "non", "j'ai mal"], horizontal=True)
        titre, detail = decider(None if rep == "silence" else rep)
        (st.error if titre == "CHUTE SANS RÉPONSE" else st.warning)(f"{titre} — {detail}")
    with st.expander("Tous les messages du catalogue (liste fermée)"):
        st.dataframe(pd.DataFrame([{"id": k, **v} if isinstance(v, dict) else {"id": k, "texte": v}
                                   for k, v in CATALOGUE[langue].items()]), hide_index=True, use_container_width=True)

# ------------------------------------------------------------------ 3. administration
with t3:
    st.subheader("Réglages (enregistrés dans config.json)")
    with st.form("admin"):
        a1, a2 = st.columns(2)
        with a1:
            n_mode = st.radio("Mode par défaut", ["domicile", "pro"], index=0 if cfg["mode"] == "domicile" else 1,
                              horizontal=True)
            st.markdown("**Consentements** (chaque capteur peut être refusé ; le système continue avec les autres)")
            n_cons = {k: st.checkbox(lbl, cfg["consentements"].get(k, False), key="c_" + k) for k, lbl in (
                ("accel", "Accéléromètre sous le matelas"), ("radar", "Radar (aucune image)"),
                ("micro", "Micro (niveaux sonores + mots-clés, jamais d'enregistrement)"),
                ("voix_proche", "Messages avec la voix enregistrée d'un proche"))}
            n_micro = st.radio("Micro", ["sur_evenement", "continu"], horizontal=True,
                               index=0 if cfg.get("micro", "sur_evenement") == "sur_evenement" else 1,
                               help="sur_evenement : ouvert seulement après une chute ou une agitation forte")
            n_langue = st.radio("Langue des messages", ["fr", "en"], horizontal=True,
                                index=0 if cfg.get("langue", "fr") == "fr" else 1)
            n_topic = st.text_input("Sujet ntfy (privé)", cfg.get("ntfy_topic", ""), type="password",
                                    help="Les sujets ntfy sont publics : jamais de donnée de santé dans les alertes réelles")
        with a2:
            dom = cfg["domicile"]
            st.markdown("**Profil domicile** (déclaré par l'aidant : des observations, pas de diagnostic)")
            n_prenom = st.text_input("Prénom", dom.get("prenom", ""))
            n_habitudes = st.text_input("Habitudes de nuit", dom.get("habitudes", ""))
            n_audition = st.selectbox("Audition", ["normale", "sourde"], index=0 if dom.get("audition") != "sourde" else 1)
            n_aide = st.text_input("Aide à la marche", dom.get("aide_marche", "aucune"))
            n_vert = st.checkbox("A souvent des vertiges en se levant", dom.get("vertiges_au_lever", False))
            n_conf = st.checkbox("Est parfois désorienté(e) la nuit", dom.get("confusion_nocturne", False))
            animaux = ["aucun", "chat", "chien"]
            n_animal = st.radio("Animal qui dort sur le lit (option)", animaux, horizontal=True,
                                index=animaux.index(cfg.get("animal_sur_le_lit", "aucun")),
                                help="Testé : un chien de 13 kg déclenche « agitation forte » en 10 s avec l'accéléro seul. "
                                     "Avec un animal, le radar est fortement conseillé.")
            st.markdown("**Contacts domicile**")
            n_contacts = st.data_editor(pd.DataFrame(dom.get("contacts", []) or [{"nom": "", "role": "aidant"}]),
                                        num_rows="dynamic", hide_index=True, key="contacts")
        st.markdown("**Seuils de détection** (à ne changer qu'en connaissance de cause)")
        det = cfg["detection"]
        s1, s2, s3, s4 = st.columns(4)
        n_lam = s1.number_input("EWMA λ", 0.05, 1.0, float(det["ewma_lambda"]), 0.05)
        n_L = s2.number_input("EWMA L", 1.0, 5.0, float(det["ewma_L"]), 0.5)
        n_h = s3.number_input("CUSUM h", 1.0, 20.0, float(det["cusum_h"]), 0.5)
        n_delai = s4.number_input("Délai entre alertes (s)", 0, 600, int(det["delai_min_entre_alertes_s"]), 10)
        if st.form_submit_button("💾 Enregistrer"):
            cfg["mode"], cfg["micro"], cfg["langue"], cfg["ntfy_topic"] = n_mode, n_micro, n_langue, n_topic
            cfg["animal_sur_le_lit"] = n_animal
            cfg["consentements"].update(n_cons)
            dom.update({"prenom": n_prenom, "habitudes": n_habitudes, "audition": n_audition, "aide_marche": n_aide,
                        "vertiges_au_lever": n_vert, "confusion_nocturne": n_conf, "langue": n_langue,
                        "contacts": [c for c in n_contacts.fillna("").to_dict("records") if c.get("nom")]})
            det.update({"ewma_lambda": n_lam, "ewma_L": n_L, "cusum_h": n_h, "delai_min_entre_alertes_s": int(n_delai)})
            ecrire_config(cfg)
            st.cache_data.clear()
            st.success("Enregistré (ancienne version : config.json.bak)")
            st.rerun()
    st.markdown("**Tester les alertes**")
    if st.button("📲 Envoyer une alerte de TEST sur ntfy"):
        if not cfg.get("ntfy_topic"):
            st.error("Pas de sujet ntfy dans config.json")
        else:
            envoyer("TEST night-agitation — alerte d'essai, aucune donnée réelle", [], cfg["ntfy_topic"], niveau=3)
            st.success("Envoyée : ton téléphone doit sonner")

# ------------------------------------------------------------------ 4. rejeu
with t4:
    st.subheader(f"Rejeu de {os.path.basename(dossier)}")
    st.caption("Données réelles de ta session (accéléro, micro en niveaux sonores) ; radar SIMULÉ par la webcam"
               + (" ; posture SIMULÉE" if posture_sim else "") + ".")
    tmax = int(out.t.max())
    if "t_rejeu" not in st.session_state:
        st.session_state.t_rejeu = 0
    b1, b2 = st.columns([1, 5])
    lecture = b1.button("▶ Lecture (×10)")
    t_sel = b2.slider("Temps (s)", 0, tmax, st.session_state.t_rejeu, step=int(cfg["periode_s"]), key="curseur")
    zone_etat, zone_graph = st.empty(), st.empty()

    def afficher(t):
        r = out[out.t <= t].iloc[-1]
        passe = [e for e in evts if e["t"] <= t]
        with zone_etat.container():
            c1, c2 = st.columns([1, 2])
            with c1:
                carte_niveau(int(r.niveau), f"phase réelle : {r.phase}", petit=True)
            with c2:
                son = r.son if isinstance(r.son, str) else "—"
                st.write(f"t = {int(r.t)} s · score {r.score:.1f} · EWMA {r.ewma:.2f} · CUSUM {r.cusum:.1f} · "
                         f"son : {son}" + (" · 🗣 parole (accéléro moins écouté)" if r.parole else ""))
                if passe:
                    e = passe[-1]
                    st.write(f"Dernier message ({int(e['t'])} s) : « {e['message']} »")
                    if e["niveau"] >= 2:
                        st.write(f"📲 alerte à : {', '.join(e['destinataires']) or '—'}")
        fig = graphique(out, phases, t0, curseur=t)
        zone_graph.pyplot(fig)
        plt.close(fig)

    if lecture:
        for t in range(t_sel, tmax + 1, int(cfg["periode_s"]) * 4):
            afficher(t)
            time.sleep(2.0)
        st.session_state.t_rejeu = 0
    else:
        afficher(t_sel)
