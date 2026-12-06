"""Détection d'une agitation qui monte : cartes de contrôle, comme en maîtrise statistique des procédés.

Phase I  : référence de la personne, calculée sur une période calme (médiane et MAD, robustes)
Phase II : surveillance -> EWMA (dérive lente) + CUSUM (petit décalage durable) + seuil fort

Niveaux : 0 calme | 1 agitation en hausse | 2 agitation forte | 3 lever probable
"""
import numpy as np


def z_robuste(x, ref):
    """Écart à la référence, en unités robustes, sur l'échelle log (un capteur amortissant
    divise tout par un facteur : le log transforme ça en simple décalage, absorbé par la référence)."""
    lx = np.log(np.clip(np.asarray(x, float), 1e-6, None))
    lr = np.log(np.clip(np.asarray(ref, float), 1e-6, None))
    med = np.nanmedian(lr)
    mad = np.nanmedian(np.abs(lr - med)) * 1.4826
    return (lx - med) / max(mad, 0.3), med, mad   # plancher : 0,3 en log ≈ variation de ×1,35


class CarteControle:
    """EWMA + CUSUM sur un score déjà centré-réduit (~0 au calme, ~1 d'écart-type)."""

    def __init__(self, lam=0.3, L=3.0, k=0.5, h=6.0, ecretage=3.0, reset_apres=6, seuil_calme=1.0):
        """reset_apres : nombre de périodes CALMES de suite (score < seuil_calme) après lesquelles la CUSUM
        est remise à zéro. Sans ça, après un épisode, elle mettait ~2 min à redescendre seule (vu le 5/12)."""
        self.lam, self.L, self.k, self.h, self.ecretage = lam, L, k, h, ecretage
        self.reset_apres, self.seuil_calme, self.calme = reset_apres, seuil_calme, 0
        self.ewma, self.cusum, self.n = 0.0, 0.0, 0
        self.lim = L * np.sqrt(lam / (2 - lam))   # limite asymptotique de l'EWMA

    def maj(self, s):
        if s is None or np.isnan(s):
            return self.ewma, self.cusum, False
        self.n += 1
        s = min(s, self.ecretage)   # écrêtage : un retournement isolé ne suffit pas, il faut une dérive durable
        self.ewma = self.lam * s + (1 - self.lam) * self.ewma
        self.cusum = min(2 * self.h, max(0.0, self.cusum + s - self.k))   # plafonné : revient vite au calme
        self.calme = self.calme + 1 if s < self.seuil_calme else 0
        if self.reset_apres and self.calme >= self.reset_apres:          # épisode terminé : on repart de zéro
            self.cusum = 0.0
        hors = self.ewma > self.lim or self.cusum > self.h
        return self.ewma, self.cusum, hors


class Niveaux:
    """Anti-clignotement : on monte après N périodes, on redescend après M périodes."""

    def __init__(self, monter=2, descendre=3):
        self.monter, self.descendre = monter, descendre
        self.niveau, self.cand, self.compte = 0, 0, 0

    def maj(self, propose):
        if propose == self.niveau:
            self.compte = 0
            return self.niveau
        if propose != self.cand:
            self.cand, self.compte = propose, 0
        self.compte += 1
        besoin = self.monter if propose > self.niveau else self.descendre
        if propose == 3 or self.compte >= besoin:   # le lever passe tout de suite
            self.niveau, self.compte = propose, 0
        return self.niveau


NOMS = {0: "calme", 1: "agitation_hausse", 2: "agitation_forte", 3: "lever_probable"}
# niveau 3 SANS posture mesurée (mouvement fort dans le haut du lit seulement) : on ne promet pas un lever
NOM_3_NON_CONFIRME = "lever_possible"
