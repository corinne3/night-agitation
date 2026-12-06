"""ÉTAPE 4 bis — PointNet : du DEEP LEARNING directement sur les NUAGES DE POINTS radar (mm-ADL).

Différence avec classif_posture.py :
- classif_posture.py : on calcule NOUS-MÊMES 32 variables (hauteurs, vitesses...) puis un arbre boosté ;
- ici, le réseau reçoit les POINTS BRUTS et apprend seul ses variables.

Entrée d'une fenêtre de 1 s : 128 points tirés parmi tous les points suivis de la fenêtre,
chacun décrit par 6 valeurs : x et y (centrés sur la silhouette), hauteur au-dessus du sol,
vitesse Doppler, force du signal (SNR), et l'INSTANT du point dans la fenêtre (0 à 1) -> le réseau voit le mouvement.

PointNet (Qi et al., 2017) : un même petit réseau traite chaque point (couches 1x1), puis un MAX sur
tous les points -> le résultat ne dépend pas de l'ordre des points (un nuage n'a pas d'ordre).
Augmentation : rotation aléatoire autour de la verticale + petit bruit (la pièce et l'orientation changent).

Validation : comme l'équipe (entraînement sub-01..09, test sub-10 + sub-11), même découpage que classif_posture.py.

Installation (une fois, version CPU ~200 Mo) :
  pip install torch --index-url https://download.pytorch.org/whl/cpu
Usage :
  python pointnet_posture.py                 (1er lancement : préparation des points, quelques minutes, puis entraînement)
  python pointnet_posture.py --epoques 30
"""
import argparse
import os
import time

import numpy as np
import pandas as pd

from classif_posture import CLASSES, VERS_CLASSE
from mmadl import HAUTEUR_RADAR, RACINE, images_radar, lister

N_PTS, FEN, PAS = 128, 1.0, 0.5
CACHE = os.path.join("resultats_mmadl", "cache_points")


def points_run(dossier, rng):
    r = pd.read_csv(os.path.join(dossier, "radar_data.csv"), on_bad_lines="skip", low_memory=False)
    r = r.apply(pd.to_numeric, errors="coerce").dropna(subset=["Frame Number", "timestamp", "Z"])
    r = r[(r.target_id >= 0) & (r.target_id <= 252)].sort_values("timestamp")
    img = images_radar(dossier).sort_values("t").reset_index(drop=True)
    img["classe"] = img.label.map(VERS_CLASSE)
    P = np.column_stack([r.X, r.Y, r.Z + HAUTEUR_RADAR, r.velocity, r.snr / 50.0]).astype(np.float32)
    tp = r.timestamp.values
    X, y, pur, yfin, ts = [], [], [], [], []
    tt = img.t.values
    for debut in np.arange(tt.min(), tt.max() - FEN, PAS):
        i, j = np.searchsorted(tt, [debut, debut + FEN])
        cl = img.classe.iloc[i:j].dropna()
        if j - i < 5 or len(cl) < 0.6 * (j - i):
            continue
        a, b = np.searchsorted(tp, [debut, debut + FEN])
        if b - a < 8:                                   # presque aucun point : fenêtre écartée
            continue
        idx = rng.choice(np.arange(a, b), N_PTS, replace=(b - a) < N_PTS)
        p = P[idx].copy()
        p[:, 0] -= p[:, 0].mean(); p[:, 1] -= p[:, 1].mean()          # centrer la silhouette (x, y)
        instant = ((tp[idx] - debut) / FEN).astype(np.float32)[:, None]
        X.append(np.hstack([p, instant]))
        maj = cl.value_counts()
        y.append(maj.index[0]); pur.append(maj.iloc[0] / len(cl)); yfin.append(cl.iloc[-1]); ts.append(debut)
    return np.array(X, dtype=np.float16), np.array(y), np.array(pur), np.array(yfin), np.array(ts)


def charger(protocoles):
    os.makedirs(CACHE, exist_ok=True)
    rng = np.random.default_rng(0)
    morceaux = []
    man = lister(); man = man[man.collection_protocol.isin(protocoles)]
    for _, m in man.iterrows():
        c = os.path.join(CACHE, f"{m.recording_id}.npz")
        if not os.path.exists(c):
            t = time.time()
            X, y, pur, yfin, ts = points_run(os.path.join(RACINE, m.release_path), rng)
            np.savez_compressed(c, X=X, y=y, pur=pur, yfin=yfin, ts=ts)
            print(f"  {m.recording_id} : {len(y)} fenêtres ({time.time() - t:.0f} s)")
        d = np.load(c, allow_pickle=True)
        morceaux.append((d["X"], d["y"], d["pur"], d["yfin"], np.full(len(d["y"]), m.subject_id)))
    X = np.concatenate([m[0] for m in morceaux]); y = np.concatenate([m[1] for m in morceaux])
    pur = np.concatenate([m[2] for m in morceaux]); yfin = np.concatenate([m[3] for m in morceaux])
    suj = np.concatenate([m[4] for m in morceaux])
    return X, y, pur, yfin, suj


def construire(torch, nn):
    class PointNet(nn.Module):
        def __init__(self, n_in=6, n_classes=len(CLASSES)):
            super().__init__()
            self.par_point = nn.Sequential(                       # le même réseau pour chaque point
                nn.Conv1d(n_in, 64, 1), nn.BatchNorm1d(64), nn.ReLU(),
                nn.Conv1d(64, 128, 1), nn.BatchNorm1d(128), nn.ReLU(),
                nn.Conv1d(128, 256, 1), nn.BatchNorm1d(256), nn.ReLU())
            self.tete = nn.Sequential(nn.Linear(256, 128), nn.BatchNorm1d(128), nn.ReLU(),
                                      nn.Dropout(0.3), nn.Linear(128, n_classes))

        def forward(self, x):                                      # x : (lot, 6, 128)
            f = self.par_point(x)
            f = torch.max(f, dim=2).values                         # MAX sur les points : l'ordre ne compte pas
            return self.tete(f)
    return PointNet()


def augmenter(torch, xb):
    """Rotation aléatoire autour de la verticale + petit bruit (sur x, y, hauteur)."""
    ang = torch.rand(xb.shape[0]) * 2 * np.pi
    c, s = torch.cos(ang)[:, None], torch.sin(ang)[:, None]
    x, y = xb[:, 0, :].clone(), xb[:, 1, :].clone()
    xb[:, 0, :], xb[:, 1, :] = c * x - s * y, s * x + c * y
    xb[:, :3, :] += 0.02 * torch.randn_like(xb[:, :3, :])
    return xb


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--protocoles", nargs="*", default=["walk", "sit", "lie", "fall"])
    ap.add_argument("--epoques", type=int, default=20)
    ap.add_argument("--toutes-fenetres", action="store_true")
    ap.add_argument("--graines", type=int, default=1,
                    help="nombre d'entraînements avec des graines différentes (ex. 3) : moyenne ± écart-type")
    a = ap.parse_args()
    try:
        import torch
        import torch.nn as nn
    except ImportError:
        raise SystemExit("PyTorch manquant : pip install torch --index-url https://download.pytorch.org/whl/cpu")
    from sklearn.metrics import accuracy_score, classification_report, confusion_matrix, f1_score, precision_score

    X, y, pur, yfin, suj = charger(a.protocoles)
    if a.toutes_fenetres:
        y = yfin
    else:
        garde = pur >= 0.6
        X, y, suj = X[garde], y[garde], suj[garde]
    cid = {c: i for i, c in enumerate(CLASSES)}
    Y = np.array([cid[c] for c in y])
    test = np.isin(suj, ["sub-10", "sub-11"])
    print(f"{len(Y)} fenêtres ({'toutes' if a.toutes_fenetres else 'pures'}) | entraînement {(~test).sum()} | test {test.sum()}")

    Xt = torch.tensor(X.astype(np.float32)).permute(0, 2, 1)       # (n, 6, 128)
    Yt = torch.tensor(Y)
    Xtest = Xt[torch.from_numpy(test)]                              # jeu de test (personnes jamais vues)
    poids = torch.tensor(len(Y[~test]) / (len(CLASSES) * np.bincount(Y[~test], minlength=len(CLASSES)).clip(1)),
                         dtype=torch.float32)
    bilan = []
    for graine in range(a.graines):
        torch.manual_seed(graine); np.random.seed(graine)
        if a.graines > 1:
            print(f"\n--- graine {graine} ---")
        net = construire(torch, nn)
        opt = torch.optim.Adam(net.parameters(), lr=1e-3, weight_decay=1e-4)
        sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, a.epoques)
        perte = nn.CrossEntropyLoss(weight=poids)
        i_tr = np.flatnonzero(~test)
        print(f"Paramètres du réseau : {sum(p.numel() for p in net.parameters()):,}".replace(",", " "))
        for ep in range(a.epoques):
            net.train(); t = time.time(); np.random.shuffle(i_tr); tot = 0
            for k in range(0, len(i_tr), 128):
                b = torch.from_numpy(i_tr[k:k + 128])
                if len(b) < 2:
                    continue
                xb = augmenter(torch, Xt[b].clone())
                opt.zero_grad(); l = perte(net(xb), Yt[b]); l.backward(); opt.step(); tot += l.item() * len(b)
            sched.step()
            net.eval()
            with torch.no_grad():
                p = torch.cat([net(Xtest[k:k + 512]).argmax(1) for k in range(0, len(Xtest), 512)]).numpy()
            print(f"  époque {ep + 1:2d}/{a.epoques} : perte {tot / len(i_tr):.3f} | test exactitude "
                  f"{accuracy_score(Y[test], p):.1%} | F1 macro {f1_score(Y[test], p, average='macro'):.3f} ({time.time() - t:.0f} s)")

        bilan.append({"graine": graine, "exactitude": accuracy_score(Y[test], p),
                      "f1_macro": f1_score(Y[test], p, average="macro"),
                      "precision_bord_lit": precision_score(Y[test], p, labels=[cid["BORD_DU_LIT"]], average="micro",
                                                            zero_division=0)})
    if a.graines > 1:
        B = pd.DataFrame(bilan)
        print("\n=== Stabilité sur", a.graines, "graines (même découpage sub-10/11) ===")
        print(B.round(3).to_string(index=False))
        print("moyenne ± écart-type : " + " | ".join(f"{c} {B[c].mean():.3f} ± {B[c].std():.3f}"
                                                     for c in ("exactitude", "f1_macro", "precision_bord_lit")))
        print("(le rapport détaillé ci-dessous et le modèle enregistré sont ceux de la DERNIÈRE graine)")
    noms = [CLASSES[i] for i in p]
    print("\n=== PointNet — test sur sub-10 + sub-11 (jamais vus) ===")
    print(classification_report(y[test], noms, labels=CLASSES, zero_division=0, digits=3))
    print(pd.DataFrame(confusion_matrix(y[test], noms, labels=CLASSES), index=[f"vrai {c}" for c in CLASSES],
                       columns=[c[:6] for c in CLASSES]).to_string())
    print("  À comparer : classif_posture.py (32 variables + arbre boosté), même découpage et même mode de fenêtres.")
    os.makedirs("models", exist_ok=True)
    torch.save(net.state_dict(), os.path.join("models", "pointnet_mmadl.pt"))
    t = time.time()
    with torch.no_grad():
        net(Xt[:256])
    print(f"Modèle : models/pointnet_mmadl.pt  ({os.path.getsize('models/pointnet_mmadl.pt') / 1024:.0f} Ko, "
          f"{(time.time() - t) / 256 * 1000:.2f} ms par fenêtre sur ce CPU)")


if __name__ == "__main__":
    main()
