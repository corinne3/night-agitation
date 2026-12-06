"""LLM local (Ollama), BRIDÉ : il aide à rédiger l'alerte soignant, il ne décide de rien.

Leçon du test du 4/12 (qwen2.5:3b, texte libre) : le LLM a proposé « préparez une sédation »,
« matériel à apporter : furosémide, apixaban », et a écrit un mauvais niveau d'alerte.
=> nouvelles règles :
  1. Le MESSAGE AU PATIENT n'est jamais écrit par le LLM : message modèle validé (interaction.py).
  2. Le LLM CHOISIT au plus 3 actions dans une LISTE FERMÉE validée ; toute autre action est ignorée.
  3. Il ajoute UNE phrase de synthèse, filtrée : mots interdits (sédation, contention, dose...),
     aucun nom de médicament du dossier, aucun niveau d'alerte.
  4. Il CITE le dossier ; une citation absente du dossier = rejet.
  5. Le NIVEAU vient toujours de la carte de contrôle, jamais du LLM.
  Rejet -> repli sur l'alerte modèle (alerte.py).

Usage : python llm.py --patient P006 --niveau 3 --modele qwen2.5:3b
        python run_session.py data/session_X --mode pro --patient P006 --v2 --llm qwen2.5:3b
"""
import argparse
import json
import re

import requests

URL = "http://localhost:11434/api/chat"

ACTIONS = {
    "accompagner_toilettes": "Accompagner aux toilettes ou proposer l'urinal",
    "lever_deux_temps": "Faire rester assis 1 minute au bord du lit avant de se lever",
    "apporter_aide_marche": "Apporter l'aide à la marche",
    "verifier_glycemie": "Contrôler la glycémie (infirmière)",
    "reorienter": "Réorienter calmement, lumière douce",
    "evaluer_douleur": "Demander s'il a mal, évaluer la douleur",
    "lit_bas_sonnette": "Lit en position basse, sonnette à portée de main",
    "presence_rassurante": "Rester quelques minutes, présence rassurante",
    "avis_medical_si_chute": "En cas de chute : avis médical (traitement anticoagulant)",
}

MOTS_INTERDITS = ("sédat", "contention", "attacher", "sangle", "injection", "dose", " mg", "comprimé",
                  "niveau", "diagnostic", "neuroleptique", "calmant", "somnifère")
# NB : ces mots ne sont PAS cités dans la consigne (un petit modèle répète ce qu'on lui interdit,
# ex. « sans sédation ») : la sécurité vient du filtre et de la liste fermée.

CONSIGNE = ("Tu aides une équipe d'hospitalisation à domicile, la nuit. Des capteurs ont détecté une agitation. "
            "Choisis UNIQUEMENT parmi les actions de cette liste, au plus 3 (identifiants exacts) :\n"
            + "\n".join(f"- {k} : {v}" for k, v in ACTIONS.items())
            + "\nRéponds UNIQUEMENT en JSON : "
            '{"actions": ["<identifiant>", ...], '
            '"synthese": "<UNE phrase factuelle de 25 mots maximum, tirée du dossier : pourquoi ces actions>", '
            '"citations_dossier": ["<extraits EXACTS du DOSSIER utilisés (pas de la SITUATION)>"]}')


def dossier_texte(profil):
    champs = [("Âge", profil.get("age")), ("Aide à la marche", profil.get("aide_marche")),
              ("Traitements", profil.get("traitements_affiches")), ("Historique", profil.get("historique")),
              ("Audition", profil.get("audition")), ("Habitudes", profil.get("habitudes"))]
    return "\n".join(f"{k} : {v}" for k, v in champs if v)


def situation_texte(niveau, duree_s, son):
    evenement = {1: "agitation en hausse", 2: "agitation forte", 3: "assis au bord du lit, lever probable"}[niveau]
    return f"SITUATION : {evenement}, depuis {int(duree_s)} s. Son entendu : {son or 'aucun'}."


def verifier(res, profil, situation=""):
    """Garde-fous. Renvoie (resultat_nettoyé, None) ou (None, raison du rejet).
    Citations acceptées : extraits du dossier OU de la situation envoyée (les deux sont vérifiables)."""
    if not isinstance(res, dict) or not all(k in res for k in ("actions", "synthese", "citations_dossier")):
        return None, "JSON incomplet"
    actions = [a for a in res["actions"] if a in ACTIONS][:3]
    if not actions:
        return None, f"aucune action de la liste validée ({res['actions']})"
    source = dossier_texte(profil) + "\n" + situation
    norm = lambda s: re.sub(r"\s+", " ", str(s).lower().replace("_", " ")).strip()
    citations = [c for c in res["citations_dossier"] if len(norm(c)) >= 4]     # « 79 », « oui » : trop triviales
    fausses = [c for c in citations if norm(c) not in norm(source)]
    if fausses:
        return None, f"citations absentes du dossier et de la situation : {fausses}"
    synth = str(res["synthese"])
    medics = [m.strip().lower() for m in (profil.get("traitements_affiches") or "").replace(",", ";").split(";") if m.strip()]
    interdits = [m for m in MOTS_INTERDITS if m in synth.lower()] + [m for m in medics if m in synth.lower()]
    if interdits:
        return None, f"synthèse refusée (mots interdits : {interdits}) — texte : « {synth} »"
    if len(synth.split()) > 35:
        return None, "synthèse trop longue"
    return {"actions": actions, "synthese": synth, "citations_dossier": citations,
            "actions_ignorees": [a for a in res["actions"] if a not in ACTIONS]}, None


def generer(profil, niveau, duree_s, son, modele="qwen2.5:3b", timeout=90):
    """Renvoie (resultat, statut). statut = 'llm' ou 'repli (raison)'."""
    situation = situation_texte(niveau, duree_s, son)
    user = f"DOSSIER :\n{dossier_texte(profil)}\n\n{situation}"
    try:
        r = requests.post(URL, timeout=timeout, json={
            "model": modele, "stream": False, "format": "json", "options": {"temperature": 0.1},
            "messages": [{"role": "system", "content": CONSIGNE}, {"role": "user", "content": user}]})
        r.raise_for_status()
        brut = json.loads(r.json()["message"]["content"])
    except Exception as e:
        return None, f"repli (Ollama indisponible ou réponse illisible : {type(e).__name__})"
    res, raison = verifier(brut, profil, situation)
    return (res, "llm") if res else (None, f"repli ({raison})")


def texte_alerte(entete, res, profil):
    aide = profil.get("aide_marche") or ""
    lignes = [entete, "Actions proposées (liste validée, choisies par le LLM local) :"]
    for a in res["actions"]:
        t = ACTIONS[a] + (f" ({aide})" if a == "apporter_aide_marche" and aide else "")
        lignes.append(f"  → {t}")
    lignes.append(f"Synthèse : {res['synthese']}")
    lignes.append("Sources dossier : " + " | ".join(res["citations_dossier"]))
    return "\n".join(lignes)


if __name__ == "__main__":
    import sys
    from contexte import charger_profil
    ap = argparse.ArgumentParser()
    ap.add_argument("--patient", default="P006")
    ap.add_argument("--niveau", type=int, default=3)
    ap.add_argument("--modele", default="qwen2.5:3b")
    a = ap.parse_args()
    cfg = json.load(open("config.json", encoding="utf-8"))
    p = charger_profil(cfg, "pro", a.patient, True)
    print("Dossier envoyé au LLM :\n" + dossier_texte(p) + "\n")
    res, statut = generer(p, a.niveau, 40, "son bref", a.modele)
    print(f"Statut : {statut}\n")
    if res:
        print(texte_alerte(f"[niveau {a.niveau} — fixé par la carte de contrôle] {p['id']}", res, p))
        if res["actions_ignorees"]:
            print(f"\n(actions hors liste ignorées : {res['actions_ignorees']})")
    else:
        sys.exit(1)
