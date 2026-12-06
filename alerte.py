"""Alerte : un message court, à la bonne personne, avec escalade.

Socle V1 : niveau, durée, son entendu, aide à la marche, traitements affichés tels quels.
Module V2 : + hypothèses de cause et actions (démonstration).
Option : vraie notification sur téléphone via ntfy.sh (gratuit, sans compte) -> ne jamais y
mettre de données de santé réelles.
"""
import requests

TITRES = {1: "Agitation en hausse", 2: "Agitation forte", 3: "LEVER PROBABLE"}


def composer(niveau, duree_s, son, profil, confirme=True):
    titre = TITRES.get(niveau, "?")
    if niveau == 3 and not confirme:
        titre = "LEVER POSSIBLE (mouvement fort, posture non mesurée)"
    lignes = [f"[{titre}] depuis {int(duree_s)} s"]
    if profil.get("lit"):
        lignes[0] += f" — {profil['id']} / {profil['lit']}"
    if son and son != "silence":
        lignes.append(f"Son entendu : {son.replace('_', ' ')}")
    if profil.get("aide_marche") and profil["aide_marche"].lower() not in ("aucune", "autonome"):
        lignes.append(f"Aide à la marche : {profil['aide_marche']}")
    if profil.get("animal", "aucun") != "aucun" and niveau <= 2:
        lignes.append(f"Un {profil['animal']} dort sur le lit : le mouvement peut venir de lui")
    if profil.get("habitudes"):
        lignes.append(f"Habitudes : {profil['habitudes']}")
    if profil.get("traitements_affiches"):
        lignes.append(f"Traitements (dossier) : {profil['traitements_affiches']}")
    v2 = profil.get("v2")
    if v2:
        lignes.append("— Module clinique V2 (démo) —")
        lignes += [f"• Cause possible : {h}" for h in v2["hypotheses"]]
        lignes += [f"→ {a}" for a in v2["actions"]]
    return "\n".join(lignes)


def destinataires(niveau, profil):
    contacts = profil.get("contacts") or []
    if niveau <= 1:          # pré-alerte : premier contact seulement
        return contacts[:1]
    return contacts          # forte / lever : tout le monde (escalade)


def envoyer(texte, contacts, ntfy_topic="", niveau=2):
    noms = ", ".join(c["nom"] for c in contacts) or "personne"
    print(f"   📲 ALERTE -> {noms}\n      " + texte.replace("\n", "\n      "))
    if ntfy_topic:
        try:
            titre = TITRES.get(niveau, "Alerte").encode("latin-1", "ignore").decode("latin-1")
            requests.post(f"https://ntfy.sh/{ntfy_topic}", data=texte.encode("utf-8"), timeout=5,
                          headers={"Title": titre, "Priority": "5" if niveau >= 3 else "4",
                                   "Tags": "rotating_light" if niveau >= 3 else "warning"})
        except Exception as e:
            print(f"      (ntfy indisponible : {e})")
