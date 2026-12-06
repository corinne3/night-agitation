"""Tests des garde-fous du LLM, sans Ollama : on simule ses réponses, dont celles vues le 4/12.
Usage : python tests_garde_fous.py"""
import json

import llm
from contexte import charger_profil

CAS = {
    "réponse correcte": ({"actions": ["accompagner_toilettes", "lever_deux_temps", "apporter_aide_marche"],
                          "synthese": "Diurétique le soir et malaise orthostatique ancien : risque au lever.",
                          "citations_dossier": ["Malaise orthostatique ancien", "Canne"]}, True),
    "sédation (vue le 4/12)": ({"actions": ["presence_rassurante"], "synthese": "Préparez une sédation si nécessaire.",
                                "citations_dossier": []}, False),
    "médicaments à apporter (vu le 4/12)": ({"actions": ["apporter_aide_marche"],
                                             "synthese": "Matériel à apporter : furosémide, apixaban.",
                                             "citations_dossier": []}, False),
    "niveau écrit par le LLM (vu le 4/12)": ({"actions": ["reorienter"], "synthese": "Niveau 2, vérifier l'état général.",
                                              "citations_dossier": []}, False),
    "action hors liste": ({"actions": ["stethoscope"], "synthese": "Vérifier.", "citations_dossier": []}, False),
    "citation inventée (vue le 4/12)": ({"actions": ["reorienter"], "synthese": "Patient confus.",
                                         "citations_dossier": ["Le patient est confus"]}, False),
    "citation tirée de la situation (vue le 4/12)": ({"actions": ["presence_rassurante"],
                                                      "synthese": "Agitation sans bruit particulier.",
                                                      "citations_dossier": ["son bref"]}, True),
    "contention": ({"actions": ["lit_bas_sonnette"], "synthese": "Envisager une contention au lit.",
                    "citations_dossier": []}, False),
}

if __name__ == "__main__":
    cfg = json.load(open("config.json", encoding="utf-8"))
    p = charger_profil(cfg, "pro", "P006", True)
    ok = 0
    for nom, (reponse, attendu_accepte) in CAS.items():
        res, raison = llm.verifier(reponse, p, llm.situation_texte(3, 40, "son_bref"))
        accepte = res is not None
        bon = accepte == attendu_accepte
        ok += bon
        print(f"{'✅' if bon else '❌'} {nom:40s} -> {'accepté' if accepte else 'rejeté : ' + raison}")
    print(f"\n{ok}/{len(CAS)} garde-fous conformes")
