"""TÂCHE 2 — Score de risque de chute HENDRICH II sur les 30 patients fictifs du hackathon,
avec un item « Get Up & Go » qui peut être MESURÉ PAR LE RADAR (voir get_up_go.py).

Hendrich II (Hendrich et al., 2003) — items et points (à vérifier sur la fiche officielle ; modèle sous licence) :
  confusion / désorientation / impulsivité 4 · dépression symptomatique 2 · élimination altérée 1 ·
  vertiges 1 · sexe masculin 1 · antiépileptiques 2 · benzodiazépines 1 ·
  Get Up & Go : se lève d'un seul mouvement 0 / pousse sur les bras, réussit 1 /
                plusieurs essais, réussit 3 / impossible sans aide 4
  RISQUE ÉLEVÉ : score >= 5

Honnêteté sur les données du tableau :
- « sexe » et « dépression » ne sont PAS renseignés -> comptés 0 et signalés (le score est un MINIMUM) ;
- la zopiclone n'est PAS une benzodiazépine (hypnotique apparenté) -> non comptée ;
- un diurétique seul n'est pas une « élimination altérée » -> seuls incontinence / infection urinaire comptent ;
- Get Up & Go « statique » : estimé depuis la mobilité déclarée (correspondance ILLUSTRATIVE) ;
  Get Up & Go « dynamique » : mesuré par le radar chaque nuit (get_up_go.py), seuils illustratifs.

Usage : python hendrich.py               -> tableau des 30 patients
        python hendrich.py --patient P006
"""
import argparse
import json

import pandas as pd

BENZODIAZEPINES = ("lorazépam", "oxazépam", "alprazolam", "diazépam", "bromazépam", "clonazépam", "prazépam")
ANTIEPILEPTIQUES = ("lévétiracétam", "valproate", "prégabaline", "gabapentine", "carbamazépine", "lamotrigine",
                    "clonazépam", "épilep")
GUG_PAR_MOBILITE = {"autonome": 0, "canne": 1, "béquilles": 3, "déambulateur": 3, "aide humaine": 4}  # ILLUSTRATIF


def gug_depuis_duree(duree_s):
    """Get Up & Go mesuré par le radar : durée couché -> debout (s). Seuils ILLUSTRATIFS, à valider cliniquement."""
    if duree_s is None:
        return None
    return 0 if duree_s < 4 else 1 if duree_s < 7 else 3 if duree_s < 12 else 4


def score(ligne, gug_mesure=None):
    g = lambda col: str(ligne.get(col, "") or "").lower()
    txt = " ".join(g(c) for c in ("Antécédents médicaux", "Traitements en cours", "Historique médical",
                                  "Motif hospitalisation"))
    items = {
        "confusion / désorientation (4)": 4 if any(k in txt for k in ("neurocognitif", "désorient", "confus")) else 0,
        "dépression (2) [non renseigné]": 0,
        "élimination altérée (1)": 1 if any(k in txt for k in ("incontinence", "urinaire")) else 0,
        "vertiges (1)": 1 if any(k in txt for k in ("vertige", "orthostatique")) else 0,
        "sexe masculin (1) [non renseigné]": 0,
        "antiépileptiques (2)": 2 if any(k in txt for k in ANTIEPILEPTIQUES) else 0,
        "benzodiazépines (1)": 1 if any(k in txt for k in BENZODIAZEPINES) else 0,
    }
    mob = g("Mobilité actuelle")
    gug_statique = next((v for k, v in GUG_PAR_MOBILITE.items() if k in mob), 0)
    items["Get Up & Go (0-4)"] = gug_mesure if gug_mesure is not None else gug_statique
    total = sum(items.values())
    return total, items, ("mesuré (radar)" if gug_mesure is not None else "estimé (mobilité)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--patient")
    ap.add_argument("--gug", type=float, help="durée couché->debout mesurée par le radar (s), pour ce patient")
    a = ap.parse_args()
    cfg = json.load(open("config.json", encoding="utf-8"))
    df = pd.read_excel(cfg["pro"]["fichier_patients"]).fillna("")
    if a.patient:
        l = df[df["ID patient"] == a.patient].iloc[0]
        total, items, src = score(l, gug_depuis_duree(a.gug))
        print(f"{a.patient} — Hendrich II = {total} ({'RISQUE ÉLEVÉ' if total >= 5 else 'risque non élevé'}), "
              f"Get Up & Go {src}")
        for k, v in items.items():
            print(f"  {k:38s} {v}")
        print("NB : sexe et dépression non renseignés dans le tableau -> score minimum.")
        return
    lignes = []
    for _, l in df.iterrows():
        total, items, src = score(l)
        lignes.append({"patient": l["ID patient"], "âge": l["Âge (ans)"], "mobilité": l["Mobilité actuelle"],
                       "Hendrich II (min.)": total, "risque élevé (>=5)": "OUI" if total >= 5 else "",
                       "confusion": items["confusion / désorientation (4)"],
                       "GUG estimé": items["Get Up & Go (0-4)"]})
    T = pd.DataFrame(lignes)
    print(T.to_string(index=False))
    print(f"\nRisque élevé : {(T['Hendrich II (min.)'] >= 5).sum()}/{len(T)} patients (score MINIMUM : sexe et dépression "
          "non renseignés ; Get Up & Go estimé depuis la mobilité, en attendant la mesure radar)")
    T.to_csv("resultats_hendrich.csv", index=False)


if __name__ == "__main__":
    main()
