"""Profil du patient selon le mode d'utilisation.

MODE DOMICILE (V1, non médical) : l'aidant remplit un petit formulaire (config.json > domicile).
MODE PRO (HAD / hôpital)        : le soignant charge le patient depuis le dossier numérique
                                  (ici : le tableau des 30 patients fictifs du hackathon).

Séparation réglementaire :
- Socle V1 : les données servent à PERSONNALISER et ALERTER (prénom, langue, audition,
  aide à la marche, habitudes, contacts). Les traitements sont seulement AFFICHÉS.
- Module clinique V2 (option, désactivé par défaut) : les données sont INTERPRÉTÉES
  (cause probable, actions de prévention). C'est ce qui relèverait d'un dispositif médical.
  Ici : démonstration uniquement, règles simples, à valider par des soignants.
"""
import pandas as pd

# ---- règles du module clinique V2 (démonstration, non validées cliniquement) ----
REGLES_V2 = [
    (("furosémide", "indapamide"), "Besoin d'uriner probable (diurétique)",
     "Proposer l'urinal ou accompagner aux toilettes ; prévoir un passage programmé la nuit"),
    (("zopiclone", "lorazépam"), "Somnolence ou confusion au réveil possible (somnifère / anxiolytique)",
     "Accompagner tout lever ; signaler au médecin pour réévaluation du traitement"),
    (("lévodopa", "hypotension orthostatique"), "Risque de malaise au lever (hypotension orthostatique)",
     "Faire rester assis 1 minute au bord du lit avant de se lever"),
    (("amlodipine", "ramipril", "losartan", "valsartan", "bisoprolol"), "Antihypertenseur : vigilance au lever",
     "Lever en deux temps (assis puis debout)"),
    (("insuline",), "Agitation + traitement par insuline : hypoglycémie possible",
     "URGENT : contrôle de la glycémie par l'infirmière"),
    (("neurocognitif", "donépézil", "mémantine"), "Désorientation nocturne probable",
     "Réorientation calme, lumière douce, présence rassurante"),
    (("apixaban", "clopidogrel"), "Anticoagulant / antiagrégant : chute = risque hémorragique",
     "Priorité haute ; en cas de chute, avis médical"),
    (("glaucome",), "Vision réduite", "Éclairer le chemin, lunettes à portée de main"),
]


def profil_domicile(cfg):
    d = cfg["domicile"]
    return {"mode": "domicile", "id": "domicile", "prenom": d.get("prenom", ""),
            "lieu": "chez vous", "langue": d.get("langue", "fr"),
            "audition": d.get("audition", "normale"), "aide_marche": d.get("aide_marche", "aucune"),
            "habitudes": d.get("habitudes", ""), "contacts": d.get("contacts", []),
            "traitements_affiches": None, "v2": None,
            # signes DÉCLARÉS par l'aidant (observations, pas d'interprétation médicale) -> socle V1
            "signes": {"se_leve_toilettes": bool(d.get("se_leve_toilettes", "toilettes" in d.get("habitudes", "").lower())),
                       "vertiges_au_lever": bool(d.get("vertiges_au_lever", False)),
                       "confusion": bool(d.get("confusion_nocturne", False)),
                       "malaise_possible": False}}


def profil_pro(cfg, patient_id=None, avec_v2=False):
    p = cfg["pro"]
    pid = patient_id or p["patient_id"]
    df = pd.read_excel(p["fichier_patients"], sheet_name=0)
    ligne = df[df.iloc[:, 0] == pid]
    if ligne.empty:
        raise ValueError(f"patient {pid} introuvable")
    r = ligne.iloc[0]
    get = lambda col: str(r.get(col, "") if pd.notna(r.get(col, "")) else "")
    antecedents, traitements = get("Antécédents médicaux"), get("Traitements en cours")
    historique, mobilite = get("Historique médical"), get("Mobilité actuelle")
    texte = (antecedents + " " + traitements + " " + historique).lower()
    profil = {"mode": "pro", "id": pid, "prenom": "", "lieu": "à l'hôpital" if cfg.get("lieu") == "hopital" else "chez vous",
              "langue": "fr", "age": int(r.get("Âge (ans)", 0) or 0),
              "audition": "sourde" if "surdité" in texte else "normale",
              "aide_marche": mobilite or "aucune", "habitudes": "",
              "contacts": p.get("contacts", []), "lit": get("Numéro de lit fictif"),
              # V1 : les traitements sont seulement affichés, sans interprétation
              "traitements_affiches": traitements, "historique": historique, "v2": None,
              # signes DÉDUITS du dossier pour choisir le message au patient.
              # NB réglementaire : déduire un message d'un traitement relève plutôt du module V2.
              "signes": {"se_leve_toilettes": any(k in texte for k in ("furosémide", "indapamide", "incontinence", "urinaire")),
                         "vertiges_au_lever": any(k in texte for k in ("orthostatique", "vertige", "lévodopa", "malaise")),
                         "confusion": any(k in texte for k in ("neurocognitif", "désorientation", "donépézil", "mémantine")),
                         "malaise_possible": "insuline" in texte}}
    if avec_v2:
        hyp, actions = [], []
        for mots, h, a in REGLES_V2:
            if any(m in texte for m in mots):
                hyp.append(h); actions.append(a)
        if "chute" in historique.lower():
            hyp.append("Antécédent de chute : risque de récidive élevé")
            actions.append("Lit en position basse, sonnette et aide à la marche à portée")
        profil["v2"] = {"hypotheses": hyp, "actions": actions,
                        "avertissement": "Module clinique V2 — démonstration, non validé cliniquement"}
    return profil


ANIMAUX = ("aucun", "chat", "chien")


def charger_profil(cfg, mode=None, patient_id=None, avec_v2=None):
    mode = mode or cfg["mode"]
    p = profil_domicile(cfg) if mode == "domicile" else \
        profil_pro(cfg, patient_id, cfg["module_clinique_v2"] if avec_v2 is None else avec_v2)
    # OPTION « animal qui dort sur le lit » (chat ou chien) : configurée par l'aidant / l'installateur
    p["animal"] = cfg.get("animal_sur_le_lit", "aucun") if cfg.get("animal_sur_le_lit", "aucun") in ANIMAUX else "aucun"
    return p


def avertissement_animal(profil, consent):
    """Testé le 6/12 : chien de 13 kg sur le canapé -> « agitation forte » en 10 s avec l'accéléro seul."""
    if profil.get("animal", "aucun") != "aucun" and not consent.get("radar", True):
        return (f"⚠ Un {profil['animal']} dort sur le lit et le radar est refusé : l'accéléro seul ne distingue pas "
                "l'animal de la personne -> fausses alertes probables. Radar fortement conseillé.")
    return None
