# Night Agitation — liste des fonctionnalités

État au 4/12/2026 au soir. Le détail technique est dans [`ARCHITECTURE.md`](ARCHITECTURE.md).

**Légende**
- ✅ **réel** : testé sur de vraies données (ma session du 4/12, ou le jeu public mm-ADL) ;
- 🟡 **SIMULÉ** : le mécanisme marche, mais les données sont simulées ;
- ⬜ **à faire**.
- 👥 : idée reprise du projet de l'équipe (Guardian 60 GHz), refaite à ma façon.

## 1. Capter (sans caméra, sans enregistrement)
| Fonction | État | Fichier | Chiffre clé |
|---|---|---|---|
| Accéléromètre sous le matelas (téléphone via phyphox) | ✅ | `capteurs.py` | ~127 Hz |
| Micro : niveaux sonores + bandes de fréquence, **rien n'est enregistré** | ✅ | `capteurs.py` | 1 s en mémoire puis effacée |
| Mots-clés hors ligne, **liste fermée** (Vosk) | ✅ | `mots.py` | 9 → 1 fausse détection après correction |
| Radar simulé par webcam (énergie de mouvement, aucune image gardée) | 🟡 | `capteurs.py` | — |
| Posture par webcam (couché / assis / debout / au sol) | 🟡 | `posture.py` | pas encore de vraie session |
| Luxmètre 👥 : nuit / lumière allumée la nuit / jour | 🟡 logique testée | `lumiere.py` | seuil 10 lux |
| Session guidée à la voix | ✅ | `protocole.py` | `--montee` : nouveau protocole de 12 min |

## 2. Détecter l'agitation qui monte
| Fonction | État | Fichier | Chiffre clé |
|---|---|---|---|
| Référence = la personne elle-même (médiane / MAD) | ✅ | `detection.py` | — |
| Cartes de contrôle EWMA + CUSUM, niveaux 0-3 sans clignotement | ✅ | `detection.py` | alerte 19 s après le début de l'agitation légère |
| Fusion des capteurs, règle « parole ≠ agitation » | ✅ | `fusion.py` | 0 fausse alerte pendant la parole |
| Avance sur le lever, sur mes sessions | ✅ (1 personne, canapé, agitation jouée) | `run_session.py` | **101 s** (4/12), **154 s** en montée lente (5/12) |
| Retour au calme plus rapide après un épisode (CUSUM remise à zéro) | ✅ | `detection.py` | 5/12 : alertes hors agitation 12 → 9, avance inchangée |
| Micro ignoré pendant que le boîtier parle | ✅ | `indices.py` | 5/12 : plus de faux « son bref » |
| « Canapé vide » par l'accéléro seul | ❌ abandonnée | `presence.py` | dépend de la place du téléphone ; 4/12 : allongée en silence jugée « vide » 100 % |
| Le mouvement précède la posture, sur un **vrai radar** | ✅ mm-ADL | `avance_lever.py` | +2 s, 93 % des 624 levers |
| Anomalies multivariées (Isolation Forest) + petit arbre exporté en C pour ESP32 | ✅ | `ia.py` | 61 % (ESP32), 65 % (forêt) |
| Un capteur refusé → on continue avec les autres | ✅ | `fusion.py` | — |

## 3. Reconnaître la posture dans un nuage de points radar
| Fonction | État | Fichier | Chiffre clé |
|---|---|---|---|
| Nuage de points, physique du radar (fantômes, ventilateur) | 🟡 | `nuage.py`, `radar_physique.py` | — |
| Suivi des silhouettes (DBSCAN + Kalman) : personne / animal / objet | 🟡 | `suivi.py` | Tobie reconnu 78 % du temps |
| Classifieur 32 variables + arbre boosté | ✅ mm-ADL | `classif_posture.py` | 76,3 % (2 personnes jamais vues) |
| **PointNet** sur les points bruts | ✅ mm-ADL | `pointnet_posture.py` | **83,6 ± 2,2 %**, précision « bord du lit » 62 % contre 34 % |
| Ablation (quelles variables comptent) | ✅ mm-ADL | `classif_posture.py --ablation` | les hauteurs d'abord |

## 4. Prédire plus tôt (3 horizons)
| Horizon | Fonction | État | Fichier | Chiffre clé |
|---|---|---|---|---|
| Heures | Score **Hendrich II** 👥 sur les 30 patients fictifs | ✅ données fictives | `hendrich.py` | 5/30 à risque élevé (minimum) |
| Heures | **Habitudes de lever** apprises nuit après nuit → pré-alerte 15 min avant | 🟡 | `habitudes.py` | 82 % des levers brusques prévenus, 0,38 pré-alerte inutile par nuit |
| Minutes | Agitation qui monte (section 2) | ✅ 1 session | — | 101 s |
| Secondes | Bord du lit / lever → le boîtier parle | ✅ mm-ADL | — | 2 s |
| — | **Get Up & Go mesuré par le radar** à chaque lever 👥 | ✅ mm-ADL | `get_up_go.py` | erreur médiane 0,5 s, mais corrélation 0,20 |

## 5. Agir
| Fonction | État | Fichier | Chiffre clé |
|---|---|---|---|
| Messages au patient : **catalogue fermé**, choisis selon le profil 👥, FR + EN | ✅ | `interaction.py` | 12 messages |
| Patient sourd → écran + veilleuse, pas de voix | ✅ | `interaction.py` | — |
| Voix hors ligne + mention « message automatique » (AI Act) | ✅ | `interaction.py` | — |
| Alerte graduée, à la bonne personne, notification qui sonne (ntfy) | ✅ | `alerte.py` | priorité 4 / 5 |
| Vérification 15 s après une chute 👥 : répond / ne répond pas | ✅ simulé + vrai micro possible | `triage.py` | — |
| Micro **éteint par défaut**, ouvert seulement après un événement | ✅ | `config.json` | — |
| **Animal sur le lit** (option chat / chien) : règle radar « animal bouge, personne immobile » → l'accéléro ne compte pas ; avertissement si radar refusé | ✅ semi-réel (vrai Tobie + vraie session) | `fusion.py`, `tobie.py` | 5/12 : accéléro seul « agitation forte » en 15 s ; avec la règle : 0 alerte (chien reconnu 100 %), niveau 1 restant (78 %) |
| Chien / personne sans radar, par le spectre des vibrations | ⬜ piste (AUC 0,90, biais : chien enregistré canapé vide) | — | Tobie 14 Hz, moi 8 Hz |
| 2e personne dans la chambre 👥 : **pro** → alerte retenue ; **domicile** → on alerte quand même | 🟡 | `suivi.py` | visiteur reconnu 83 % du temps ; 10 s sans alerte après son départ |
| LLM local **bridé** (Ollama) pour l'alerte soignant | ✅ | `llm.py` | 8/8 garde-fous |

## 6. Profils, réglementation, vie privée
| Fonction | État | Fichier |
|---|---|---|
| 2 modes : **domicile** (formulaire aidant) / **HAD-hôpital** (dossier patient) | ✅ | `contexte.py` |
| Module clinique **V2** séparé (dispositif médical) ; la V1 affiche sans interpréter | ✅ démo | `contexte.py` |
| Consentement **par capteur** | ✅ | `config.json` |
| Aucune donnée de santé dans les notifications | ✅ | `alerte.py` |

## 7. Voir et rejouer
| Fonction | État | Fichier |
|---|---|---|
| **Interface** : soignant / aidant (avec habitudes), boîtier, administration, rejeu | ✅ (Streamlit) | `interface.py` |
| Rejeu d'une session en ligne de commande | ✅ | `run_session.py` |
| Nuits simulées de 8 h, à partir de mes niveaux réels | 🟡 | `simulateur.py` |
| Vidéos de démo (sans rien filmer) | ✅ | `make_video.py`, `nuage.py`, `suivi.py` |

## 8. À faire
- ✅ Vraie session `--montee` faite le 5/12 (154 s).
- ⬜ Tobie qui me rejoint **pendant que je suis allongée** (vrai test de la règle et de la piste du spectre).
- ⬜ Vraie posture (webcam) au lieu de la posture SIMULÉE.
- ⬜ Détecter **la sortie** du soignant (porte), au lieu de 10 s de mémoire.
- ⬜ Habitude qui change vraiment (décalage d'1 h, nouveau traitement).
- ⬜ PointNet en « une personne de côté ».
- ⬜ Brancher le vrai radar de l'équipe ; mode temps réel ; tests sur de vraies nuits, dans un lit.
