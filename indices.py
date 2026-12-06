"""Transforme les mesures brutes d'une session en indices par période (par défaut 5 s).

Sortie : un DataFrame, une ligne par période, avec
  accel  : écart-type de la norme de l'accélération (énergie de mouvement)
  radar  : énergie de mouvement moyenne + position verticale du mouvement (cy)
  micro  : niveau moyen et max (dB), parts grave/médium/aigu
  phase  : la vérité terrain du protocole (si elle existe)
"""
import json
import os

import numpy as np
import pandas as pd


def _jsonl(p):
    with open(p, encoding="utf-8") as f:
        return [json.loads(l) for l in f if l.strip()]


def charger_phases(dossier):
    p = os.path.join(dossier, "phases.jsonl")
    if not os.path.exists(p):
        return []
    ph = _jsonl(p)
    debuts = [x for x in ph if x["evenement"] == "debut"]
    fins = [x for x in ph if x["evenement"] == "fin"]
    return [(d["ts"], f["ts"], d["valeurs"]["phase"]) for d, f in zip(debuts, fins)]


def intervalles_voix(dossier, marge_s=1.0):
    """Moments où le PC / boîtier PARLAIT lui-même : le micro ne doit pas les compter comme des sons de la chambre.
    - événements « voix_debut / voix_fin » écrits par protocole.py (sessions à partir du 5/12 au soir) ;
    - sinon : les trous entre deux phases (la consigne est dite juste avant chaque phase) + le bip de début."""
    p = os.path.join(dossier, "phases.jsonl")
    if not os.path.exists(p):
        return []
    ev = _jsonl(p)
    dv = [x["ts"] for x in ev if x["evenement"] == "voix_debut"]
    fv = [x["ts"] for x in ev if x["evenement"] == "voix_fin"]
    if dv:
        return [(d, f + marge_s) for d, f in zip(dv, fv)]
    ph = charger_phases(dossier)
    res = []
    for (d1, f1, _), (d2, _, _) in zip(ph, ph[1:]):
        if d2 - f1 > 0.3:
            res.append((f1, d2 + marge_s))            # la consigne, puis le bip au début de la phase
    if ph and ph[-1][1]:
        res.append((ph[-1][1], ph[-1][1] + 6))         # « Session terminée. Merci ! »
    return res


def indices_session(dossier, periode_s=5, consentements=None):
    c = consentements or {"accel": True, "radar": True, "micro": True, "posture": True}
    phases = charger_phases(dossier)
    t0 = phases[0][0] if phases else None
    blocs, micro_masque_s = {}, 0

    p = os.path.join(dossier, "accel.csv")
    if c.get("accel", True) and os.path.exists(p):
        a = pd.read_csv(p)
        a["norme"] = np.sqrt(a.ax ** 2 + a.ay ** 2 + a.az ** 2)
        t0 = t0 or a.ts.min()
        a["k"] = ((a.ts - t0) // periode_s).astype(int)
        blocs["accel"] = a.groupby("k")["norme"].std().rename("accel")

    p = os.path.join(dossier, "radar.jsonl")
    if c.get("radar", True) and os.path.exists(p):
        r = pd.DataFrame([{"ts": x["ts"], **x["valeurs"]} for x in _jsonl(p)])
        t0 = t0 or r.ts.min()
        r["k"] = ((r.ts - t0) // periode_s).astype(int)
        g = r.groupby("k")
        blocs["radar"] = g["energie_mouvement"].mean().rename("radar")
        # position du mouvement pondérée par l'énergie (None si pas de mouvement)
        r["w"] = r["energie_mouvement"].where(r["cy"].notna(), 0)
        blocs["radar_cy"] = (r.assign(p=r.cy.fillna(0) * r.w).groupby("k")["p"].sum()
                             / g["w"].sum().replace(0, np.nan)).rename("radar_cy")

    p = os.path.join(dossier, "micro.jsonl")
    if c.get("micro", True) and os.path.exists(p):
        m = pd.DataFrame([{"ts": x["ts"], **x["valeurs"]} for x in _jsonl(p)])
        voix = intervalles_voix(dossier)
        masque = np.zeros(len(m), bool)
        for d, f in voix:
            masque |= (m.ts >= d - 1.0) & (m.ts < f)    # mesure sur 1 s : celle qui chevauche le début compte aussi
        m = m[~masque]
        micro_masque_s = int(masque.sum())
        t0 = t0 or m.ts.min()
        m["k"] = ((m.ts - t0) // periode_s).astype(int)
        g = m.groupby("k")
        blocs["micro_db"] = g["db"].mean().rename("micro_db")
        blocs["micro_db_max"] = g["db_max_100ms"].max().rename("micro_db_max")
        blocs["micro_medium"] = g["medium"].mean().rename("micro_medium")

    p = os.path.join(dossier, "posture.jsonl")
    simulee = False
    if not os.path.exists(p) and os.path.exists(os.path.join(dossier, "posture_simulee.jsonl")):
        p, simulee = os.path.join(dossier, "posture_simulee.jsonl"), True
    if c.get("posture", True) and os.path.exists(p):
        q = pd.DataFrame([{"ts": x["ts"], "posture": x["evenement"], **x["valeurs"]} for x in _jsonl(p)])
        t0 = t0 or q.ts.min()
        q["k"] = ((q.ts - t0) // periode_s).astype(int)
        for nom in ("assis", "debout", "sol"):
            blocs[f"posture_{nom}"] = (q.posture == nom).groupby(q.k).mean().rename(f"posture_{nom}")
        if "hauteur" in q:
            blocs["hauteur"] = q.groupby("k")["hauteur"].mean().rename("hauteur")
        if "deplacement_lateral" in q:
            blocs["bord"] = q.groupby("k")["deplacement_lateral"].mean().rename("bord")

    df = pd.concat(blocs.values(), axis=1).sort_index()
    df = df[df.index >= 0]
    df["t"] = df.index * periode_s          # secondes depuis le début
    df["ts"] = t0 + df["t"]
    df["phase"] = None
    for d, f, nom in phases:
        df.loc[(df.ts + periode_s / 2 >= d) & (df.ts + periode_s / 2 < f), "phase"] = nom
    df = df.reset_index(drop=True)
    df.attrs["posture_simulee"] = simulee
    df.attrs["micro_masque_s"] = micro_masque_s
    return df, phases, t0
