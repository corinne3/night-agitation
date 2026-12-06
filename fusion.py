"""Fusion des 3 capteurs -> un score d'agitation -> carte de contrôle -> niveaux.

Règle clé, observée sur les vraies données : l'accéléro capte aussi les vibrations de la voix.
Quand le micro entend de la parole, on baisse le poids de l'accéléro (parole ≠ agitation).
Un capteur absent (refus de consentement, panne) : on continue avec les autres, confiance réduite.
"""
import numpy as np
import pandas as pd

from detection import NOM_3_NON_CONFIRME, CarteControle, Niveaux, NOMS, z_robuste


def analyser(df, cfg):
    d, fu = cfg["detection"], cfg["fusion"]
    periode = cfg["periode_s"]
    ref = df.t < cfg["phase1_s"]                  # phase I : la référence
    out = df.copy()

    capteurs = [c for c in ("accel", "radar") if c in df and df[c].notna().any()]
    for c in capteurs:
        out[f"z_{c}"], _, _ = z_robuste(df[c], df.loc[ref, c])

    if "micro_db_max" in df and df["micro_db_max"].notna().any():
        ref_max = np.nanmedian(df.loc[ref, "micro_db_max"])
        ref_moy = np.nanmedian(df.loc[ref, "micro_db"])
        out["parole"] = df["micro_db_max"] > ref_max + fu["parole_db_au_dessus_reference"]
        out["son"] = [evenement_son(m, x, ref_moy, ref_max) for m, x in zip(df["micro_db"], df["micro_db_max"])]
    else:
        out["parole"] = False
        out["son"] = None

    carte = CarteControle(d["ewma_lambda"], d["ewma_L"], d["cusum_k"], d["cusum_h"],
                          reset_apres=int(d.get("cusum_reset_apres_s", 30) // periode),
                          seuil_calme=d.get("cusum_reset_seuil", 1.0))
    niv = Niveaux(d["epoques_pour_monter"], d["epoques_pour_descendre"])
    lignes, explique_animal = [], []
    for i, r in out.iterrows():
        poids, valeurs = [], []
        # RÈGLE « ANIMAL SUR LE LIT » (comme « parole ≠ agitation ») : le radar voit l'animal bouger et la personne
        # immobile -> la vibration du lit vient de l'animal, l'accéléro ne compte plus pour cette période.
        animal_explique = bool(r.get("animal_bouge", False)) and "radar" in capteurs \
            and not np.isnan(r.get("z_radar", np.nan)) and r["z_radar"] < d.get("seuil_personne_immobile_z", 2.0)
        for c in capteurs:
            z = r[f"z_{c}"]
            if np.isnan(z) or (c == "accel" and animal_explique):
                continue
            w = fu["poids"][c]
            if r["parole"]:
                w *= fu["poids_accel_si_parole"] if c == "accel" else fu["poids_radar_si_parole"]
            poids.append(w); valeurs.append(z)
        score = float(np.average(valeurs, weights=poids)) if poids else np.nan
        confiance = round(sum(fu["poids"][c] for c in capteurs) / sum(fu["poids"].values()), 2)
        if i * periode < cfg["phase1_s"]:          # pendant la phase I on n'alerte pas
            ewma, cus, hors = carte.maj(score)
            lignes.append((score, ewma, cus, 0, 0, confiance)); explique_animal.append(False); continue
        # parole entendue : le mouvement s'explique par la parole -> pas compté comme agitation
        explique_par_parole = bool(r["parole"]) and not np.isnan(score) and score < d["seuil_forte_z"]
        ewma, cus, hors = carte.maj(min(score, 0.0) if explique_par_parole else score)
        propose = 0
        if hors:
            propose = 1
        if not np.isnan(score) and score >= d["seuil_forte_z"]:
            propose = 2
        if "posture_assis" in out:      # radar à nuage de points (ou sa simulation) : posture mesurée
            leve = (r.get("posture_assis", 0) or 0) + (r.get("posture_debout", 0) or 0)
            if leve >= 0.5 and (i * periode) >= cfg["phase1_s"]:
                propose = 3
            if (r.get("posture_sol", 0) or 0) >= 0.5:
                propose = 3
        else:                            # radar simple : approximation par la position du mouvement
            cy = r.get("radar_cy", np.nan)
            if propose == 2 and cy is not None and not np.isnan(cy) and cy < d["seuil_lever_cy"]:
                propose = 3
        lignes.append((score, ewma, cus, propose, niv.maj(propose), confiance))
        explique_animal.append(animal_explique)

    out[["score", "ewma", "cusum", "propose", "niveau", "confiance"]] = pd.DataFrame(lignes, index=out.index)
    out["animal_explique"] = explique_animal
    out["lever_confirme"] = "posture_assis" in out            # niveau 3 confirmé par une posture mesurée ?
    out["niveau_nom"] = out["niveau"].map(NOMS)
    if "posture_assis" not in out:
        out.loc[out.niveau == 3, "niveau_nom"] = NOM_3_NON_CONFIRME
    out.attrs["limite_ewma"] = carte.lim
    out.attrs["cusum_h"] = d["cusum_h"]
    return out


def evenement_son(db_moy, db_max, ref_moy, ref_max):
    """Événement sonore par période, à partir des seuls niveaux (aucun son conservé)."""
    if db_max is None or np.isnan(db_max) or db_max - ref_max < 15:
        return "silence"
    if db_moy - ref_moy > 30:
        return "parole_ou_appel"
    return "son_bref"


def baseline_tapis(df, cfg, seuil_z=3.0):
    """Comparaison : un « tapis » naïf qui sonne dès qu'un mouvement dépasse un seuil."""
    ref = df.t < cfg["phase1_s"]
    z, _, _ = z_robuste(df["accel"], df.loc[ref, "accel"])
    return pd.Series(z > seuil_z, index=df.index)


def evaluer(out, phases, t0, cfg, tapis=None):
    """Mesures pour le jury : avance avant le lever, fausses alertes au calme et pendant la parole."""
    res = {}
    def debut(nom):
        return next((d - t0 for d, f, n in phases if n == nom), None)
    t_leg, t_lev = debut("agitation_legere"), debut("lever")
    alerte = out[(out.niveau >= 1) & (out.t >= cfg["phase1_s"])]
    if t_leg is not None:
        premiere = alerte[alerte.t >= t_leg - cfg["periode_s"]]
        if len(premiere):
            tp = float(premiere.t.iloc[0])
            res["premiere_alerte_s_apres_debut_agitation_legere"] = round(tp - t_leg, 1)
            if t_lev is not None:
                res["avance_sur_le_lever_s"] = round(t_lev - tp, 1)
    calme = out[(out.phase == "calme") & (out.t >= cfg["phase1_s"])]
    res["periodes_calmes_surveillees"] = int(len(calme))
    res["fausses_alertes_calme"] = int((calme.niveau >= 1).sum())
    parole = out[out.phase.fillna("").str.match(r"(parole|mot:|phrases|toux)")]
    res["periodes_parole"] = int(len(parole))
    res["fausses_alertes_parole"] = int((parole.niveau >= 1).sum())
    silence = out[out.phase.fillna("").str.startswith("silence")]
    res["fausses_alertes_silence"] = int((silence.niveau >= 1).sum())
    tobie = out[out.phase == "tobie"]                  # protocole --montee : le chien bouge, la personne est immobile
    if len(tobie):
        res["periodes_tobie"] = int(len(tobie))
        res["fausses_alertes_tobie"] = int((tobie.niveau >= 1).sum())
    if tapis is not None:
        hors_agit = out.phase.fillna("").str.match(r"(calme|silence|parole|mot:|phrases|toux)") & (out.t >= cfg["phase1_s"])
        res["tapis_naif_fausses_alertes"] = int((tapis & hors_agit).sum())
        res["systeme_fausses_alertes"] = int(((out.niveau >= 1) & hors_agit).sum())
    return res
