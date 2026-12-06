# Night Agitation — dossier technique

> Liste synthétique de toutes les fonctionnalités, avec leur état (réel / SIMULÉ / à faire) : [`FONCTIONNALITES.md`](FONCTIONNALITES.md).

**Hackathon IA en Santé, Toulouse, 3–4 décembre 2026. Défi 1 : prévenir les chutes avant qu'elles ne surviennent.**

Ce dossier couvre les modules accéléromètre, micro, radar simulé, détection, fusion, modes, interaction et alerte, préparés par Corinne Bergès. Le radar réel et la GoPro sont pris en charge par l'équipe.

---

## 1. Le problème, tel que les sponsors l'ont posé
- **La plupart des chutes ont lieu la nuit** : une personne confuse se lève seule et tombe. La nuit, il y a 1 infirmière et 1 aide-soignante pour 20 patients.
- **Les solutions du marché détectent la chute *après* coup** : bracelets, radar, caméra. Les équipements coûtent 12 à 15 k€ par chambre, et les montres ne sont pas portées la nuit.
- **La demande des sponsors** : *repérer les signaux faibles* (agitation inhabituelle), **agir avant le lever**, puis **interagir** avec la personne et **mobiliser le bon professionnel**.
- **Le choix de l'équipe : partir du domicile (HAD).** Ce qui marche à bas coût à domicile se transpose à l'hôpital ; l'inverse n'est pas vrai. Selon la HAS, 70 % des chutes ont lieu à domicile.

## 2. La chaîne complète
```
CAPTEURS (sans caméra)          TRAITEMENT SUR PLACE                ACTION
accéléro sous matelas ─┐
radar 60 GHz ──────────┼─> indices par période (5 s) ─> fusion ─> carte de contrôle ─> niveau 0-3
micro (sans enreg.) ───┘          │                       ▲              (EWMA+CUSUM)        │
                                  └─ parole ? ────────────┘                                  ▼
                                                     profil (aidant ou dossier) ─> message apaisant + alerte graduée
```

## 3. Les capteurs : pourquoi ces 3, et pourquoi ils se complètent
| | Radar | Accéléro ou piézo sous le matelas | Micro |
|---|---|---|---|
| Agitation fine dans le lit | moyen | **excellent** | faible |
| Position, sortie du lit, chute | **excellent** | moyen | bruit de chute |
| Gémissement, appel, mots | — | — | **excellent** |
| Parler au patient | — | — | haut-parleur |
| Vie privée | aucune image | invisible | **traitement sur place, rien d'enregistré** |

**Démontré sur données réelles** : l'accéléro capte aussi les vibrations de la voix. **Le micro lève l'ambiguïté** : quand il y a de la parole, ce n'est pas de l'agitation (voir le §8).

### Matériel cible et coût (prototype, prix indicatifs à vérifier)
- **Boîtier de chevet** :
  - composants : ESP32-S3 (ou Raspberry Pi pour plus d'IA embarquée), radar (24 GHz HLK-LD2410 ou 60 GHz pour la respiration), micro numérique INMP441, ampli MAX98357A, haut-parleur et anneau LED (veilleuse) ;
  - **27 à 73 €**, plus 22 à 35 € pour un radar 60 GHz.
- **Pochette sous le matelas** :
  - composants : ESP32 avec Bluetooth, accéléromètre LIS3DH (réveil sur mouvement) et batterie ;
  - fonctionnement : **sans fil**, en Bluetooth Low Energy ; la pochette envoie **un indice toutes les 30 s** et dort le reste du temps ;
  - **15 à 25 €**.
- **Installation** : 2 objets, 1 prise, 10 minutes, comme un babyphone. **Aucune calibration n'est demandée à la personne** : l'installateur fait un test d'1 min, lit vide, puis le système apprend la personne pendant ses 2 ou 3 premières nuits.
- **Pour la démo** :
  - **téléphone (phyphox, en Wi-Fi)** → simule la pochette sous le matelas ;
  - **webcam réduite aux sorties d'un radar** → simule le radar ;
  - **PC** → simule le boîtier. Le code Python tournera tel quel sur un Raspberry Pi.

## 4. Les modules et le format commun
**Le format commun : une ligne JSON par mesure**, partagé avec l'équipe.
```json
{"ts": 1764803200.12, "source": "accel|micro|radar|protocole", "type": "mesure|evenement|phase",
 "indice": 0.42, "evenement": null, "niveau": null, "confiance": null, "valeurs": {...}}
```

| Fichier | Rôle |
|---|---|
| `schema.py` | Le format commun, l'horloge commune, l'écriture JSONL thread-safe |
| `capteurs.py` | **Accéléro** (phyphox en Wi-Fi, ~127 Hz) · **Micro** (tampon d'1 s en mémoire, indicateurs puis effacement) · **Radar simulé** (énergie de mouvement, part du champ en mouvement, position du mouvement ; aucune image gardée) |
| `protocole.py` | **Session d'enregistrement guidée** : consignes à l'écran, bips, vérité terrain notée automatiquement, touche `t` pour l'animal |
| `analyse_rapide.py` | Graphique de contrôle d'une session |
| `indices.py` | Mesures brutes → indices par période de 5 s (30 s pour une vraie nuit) |
| `detection.py` | Cartes de contrôle EWMA + CUSUM, niveaux avec anti-clignotement |
| `fusion.py` | Fusion des capteurs, règle « parole ≠ agitation », événements sonores, évaluation |
| `contexte.py` | **2 modes** : Domicile (formulaire aidant) et Pro (dossier patient), avec le **module clinique V2 séparé** |
| `interaction.py` | Messages apaisants, lumière si le patient est sourd, dialogue, voix hors ligne (pyttsx3), mention « message automatique » |
| `alerte.py` | Message d'alerte, destinataires selon le niveau, option notification réelle via ntfy |
| `mots.py` | Mots-clés avec Vosk, **liste fermée** : le modèle ne peut rien produire d'autre |
| `run_session.py` | Rejoue une session à travers toute la chaîne → événements, figure, mesures |
| `simulateur.py` | Nuits de 8 h construites à partir des niveaux réels mesurés |
| `make_video.py` | Vidéo de démo, sans rien filmer |
| `config.json` | Mode, consentements par capteur, micro (`sur_evenement` / `continu`), langue, paramètres, mots-clés, profil aidant, patient |
| `nuage.py`, `radar_physique.py`, `suivi.py` | Radar à nuage de points **SIMULÉ** : nuage + boîte du lit, physique (Doppler, fantômes, ventilateur), puis **suivi** DBSCAN + Kalman, classes personne / animal / objet, **règle de la 2e personne** |
| `mmadl.py`, `avance_lever.py` | **Vraies données radar** (mm-ADL, TI IWR6843) : lecture, nettoyage des étiquettes, **avance du mouvement sur la posture** |
| `classif_posture.py`, `pointnet_posture.py` | Posture depuis le nuage réel : 32 variables + arbre boosté, ou **PointNet** sur les points bruts |
| `hendrich.py`, `get_up_go.py` | Score **Hendrich II** sur les 30 patients fictifs ; **Get Up & Go mesuré par le radar** à chaque lever |
| `triage.py` | **Vérification 15 s après une chute** (répond / ne répond pas) |
| `lumiere.py` | **Luxmètre** (téléphone via phyphox ; BH1750 dans le produit) : nuit / lumière allumée / jour |
| `interface.py` | **Interface Streamlit** : soignant-aidant, boîtier, administration, rejeu |

## 5. La détection : la maîtrise statistique des procédés appliquée au sommeil
1. **Indice par période** :
   - accéléro : l'écart-type de la norme de l'accélération ;
   - radar : l'énergie de mouvement moyenne ;
   - micro : le niveau moyen et le niveau maximal sur 100 ms.
2. **Échelle logarithmique + référence propre à la personne (phase I)** : on prend la médiane et l'écart absolu médian (MAD), deux statistiques robustes aux valeurs aberrantes, sur une période calme.
   - Un matelas qui **atténue** le signal le divise par un facteur. En log, ce facteur devient un simple décalage, **absorbé par la référence**. C'est pourquoi le type de matelas compte peu.
   - L'écart à la référence est plafonné en bas à 0,3 en log, soit environ ×1,35 : un capteur très stable ne devient pas hypersensible.
3. **Phase II, deux cartes de contrôle** :
   - **EWMA** (λ = 0,3, L = 3) : une moyenne lissée qui détecte une **dérive progressive** ;
   - **CUSUM** (k = 0,5, h = 6) : un cumul des écarts qui détecte un **petit décalage durable** ;
   - **entrées écrêtées à 3** : un retournement isolé ne suffit pas à déclencher, il faut une agitation qui dure.
4. **Niveaux** : 0 calme · 1 agitation en hausse (EWMA ou CUSUM hors limite) · 2 agitation forte (score ≥ 8 pendant au moins 10 s) · 3 lever probable (forte + mouvement en haut du champ).
5. **Anti-clignotement** : 2 périodes pour monter d'un niveau, 3 pour redescendre ; le lever passe immédiatement.

## 6. La fusion
- **Score** : moyenne pondérée des écarts de l'accéléro et du radar (poids 0,5 chacun).
- **Règle « parole ≠ agitation »** :
  - si le micro entend de la parole (pic à plus de 20 dB au-dessus de la référence), le poids de l'accéléro passe à 0,25 et celui du radar à 0,5 ;
  - si le score reste en dessous du seuil « forte », **le mouvement est expliqué par la parole** et n'alimente pas la carte de contrôle ;
  - la parole elle-même reste un **événement sonore** (« parole ou appel »).
- **Capteur absent** (refus de consentement ou panne) : on continue avec les autres, avec une confiance réduite.
- **Événements sonores** (déduits des seuls niveaux) : silence / parole ou appel / son bref.

## 7. Les deux modes et la réglementation
| | **Mode Domicile** (aidant) | **Mode Pro** (HAD, hôpital) |
|---|---|---|
| Configuration | Formulaire : prénom, langue, audition, habitudes, contacts | Dossier patient (ici : le tableau des 30 patients fictifs) |
| Usage des données | **Personnaliser et alerter** | Idem, et les traitements sont **affichés** |
| Module clinique V2 | — | **Option** : causes probables et actions déduites des traitements et antécédents |
| Statut | **Assistance, non médical** | V1 non médical, **V2 = dispositif médical** |

- **Ce n'est pas la donnée injectée qui fait le dispositif médical, c'est son usage** : interpréter pour une décision médicale (guide européen MDCG 2019-11, règle 11 du MDR).
- **Stratégie** : mettre la V1 sur le marché d'abord (marquage CE radio, RGPD), puis la V2 avec un partenaire clinique et une étude. Une V2 en classe IIa coûte souvent plus de 100 k€ et prend 12 à 24 mois.
- **AI Act** :
  - la reconnaissance des émotions est interdite au travail et dans l'enseignement **sauf raison médicale ou de sécurité** (art. 5.1.f), et **la détection de la douleur ou de la fatigue n'est pas de la reconnaissance d'émotions** (considérant 18) ;
  - obligation de transparence : la personne doit savoir que la voix est automatique.
- **RGPD** :
  - consentement **par capteur**, révocable à tout moment ;
  - analyse d'impact sur la vie privée (AIPD) ;
  - hébergeur certifié pour les données de santé si elles vont dans le cloud ;
  - micro coupable par un bouton physique, avec une LED qui indique quand il est actif.
- Ce cadrage n'est pas un avis juridique : il est à faire valider par un spécialiste réglementaire.

## 8. Résultats sur données réelles (session du 4/12, 10 min, 1 personne, sur un canapé)
| Mesure | Valeur |
|---|---|
| Rapport agitation forte / calme | accéléro **×25**, radar ×6,6 |
| Rapport agitation légère / calme (le signal précoce) | accéléro ×1,6, radar ×2,2 : faible, mais durable → détecté par l'EWMA |
| Première alerte après le début de l'agitation légère | **19 s** |
| **Avance sur le moment où elle s'assoit** | **101 s** |
| Fausses alertes au calme | **0** sur 24 périodes |
| Fausses alertes pendant la parole | **0** avec le micro, **33** sans le micro |
| Tapis naïf (un seuil sur l'accéléro) | 13 fausses alertes, contre 4 pour le système (traîne après l'agitation) |
| **Mots-clés (Vosk, liste fermée, hors ligne)** | **17/17 reconnus**, 0 confusion entre mots |
| Fausses détections dans des phrases ordinaires | 9 avec la liste seule (« ce soir » → « soif ») → **1** après assemblage des expressions (mots dans l'ordre, à moins de 0,8 s d'écart) et seuil de confiance de 0,8 |
| Voix (pyttsx3, voix française de Windows) et notification sur téléphone (ntfy, priorité haute ou urgente) | Testées sur le PC et le téléphone : **fonctionnent** |
| **Nuits simulées** (10 nuits de 8 h, tirées des niveaux réels) | **0,4 fausse alerte par nuit** contre ~12 pour le tapis ; alerte **~24 min avant le lever** contre 5 min ; **5 levers sur 5** anticipés |

**Limites, honnêtement** :
- 1 personne, 1 session, sur un canapé et pas dans un lit ;
- la simulation réutilise les mêmes données, donc elle est **optimiste** ;
- le « lever » est repéré par la position du mouvement dans le champ de la webcam : c'est une approximation ;
- les règles du module V2 sont des exemples, **non validées cliniquement**.

## 8 bis. Les briques d'IA (`ia.py`, `llm.py`, `posture.py`)
| Brique | Où elle tourne | Résultat sur la session réelle (indicatif) |
|---|---|---|
| **Détection d'anomalies multivariée** (Isolation Forest), apprise sur 60 s calmes de la personne | ESP32 ou Raspberry Pi | AUC agitation légère / calme **0,74** ; 1 période calme sur 72 signalée à tort ; **plus lente que l'EWMA** (41 s d'avance contre 101 s) car elle n'a pas de mémoire. Elle **complète** les cartes de contrôle, elle ne les remplace pas. |
| **Classifieur** (forêt aléatoire, 200 arbres), validation **par blocs de 30 s** | Raspberry Pi | Exactitude **65 %** : calme et parole **bien reconnus** (F1 0,80 et 0,87). En revanche, **« se retourne » est confondu avec « s'assoit »** (15 sur 25). |
| **Même classifieur en arbre de profondeur 4, exporté en C** (`classifieur_esp32.c`) | **ESP32** | Exactitude **61 %** avec environ 10 tests : quelques Ko |
| **Posture par webcam** (MediaPipe, règles lisibles) = simulation d'un **radar à nuage de points** | Raspberry Pi | Couché, assis, debout, au sol ; **aucune image gardée**. Quand la posture est disponible, **le lever est mesuré** au lieu d'être approché par le mouvement. |
| **LLM local** (Ollama) : rédige l'alerte soignant et personnalise le message apaisant | Raspberry Pi ou serveur HAD | **Garde-fous** : le LLM ne décide pas du niveau, il **cite le dossier** (citation absente → rejet), message patient court et sans contenu médical, sinon **repli** sur les modèles. |

**L'enseignement clé** : sans posture, aucun modèle ne distingue « se retourne » de « s'assoit », parce que les deux ont la même énergie de mouvement. **C'est exactement ce qu'apporte le radar à nuage de points** de la version Raspberry Pi.

**Test avec une posture SIMULÉE** (`simuler_posture.py`, en attendant un vrai enregistrement) : l'exactitude passe de **65 % à 81 %** (forêt) et de **61 % à 80 %** (arbre ESP32) ; « s'assoit » est reconnu 12 fois sur 12. **Attention : ce résultat est circulaire.** La posture simulée est construite à partir des phases, donc il montre **le mécanisme**, pas la performance réelle. La mesure réelle viendra avec `protocole.py --posture`.

**Protocole guidé à la voix** (`protocole.py --posture`) :
- les consignes sont dites à voix haute, plus besoin de lire l'écran ;
- au départ, le cadrage est vérifié automatiquement (« je ne vois pas tes pieds : recule le PC ») ;
- PC à environ 3 m ;
- en fin de protocole : phase **au sol** (seuil de 10 % de la hauteur de l'image), précédée d'une nouvelle vérification du cadrage.

**Deux gammes de produit** :
- **ESP32, environ 40 €, pour les familles** : cartes de contrôle + anomalies + petit arbre + mots-clés ;
- **Raspberry Pi avec radar à nuage de points, pour l'HAD et l'hôpital** : + posture + forêt + LLM local.

## 8 ter. Sur de VRAIES données radar : mm-ADL
Jeu public **mm-ADL** (Han, Wang, Bolic — DOI 10.5281/zenodo.22405011) : radar TI IWR6843 à 1,5 m de haut, 11 personnes, protocoles marche / assis / couché / chute. Les données ne sont **pas** dans le dépôt (licence non précisée).

**1. Le mouvement précède-t-il la posture ? (`avance_lever.py`)** — oui :
- carte EWMA sur l'énergie de mouvement, comparée au moment où la hauteur du nuage monte de 25 cm ;
- **avance médiane +1,98 s**, mouvement détecté en premier dans **93 % des 624 levers**, 1 % de fausses alertes ;
- sub-07 est un profil difficile (reste couché 7,3 s, référence bruitée).

**2. Reconnaître la posture dans le nuage (`classif_posture.py`, `pointnet_posture.py`)**
| | Arbre boosté, 32 variables | PointNet (points bruts) |
|---|---|---|
| Test sur sub-10 + sub-11 (jamais vus), fenêtres pures | **81,9 %**, F1 pondéré 0,832 | **89,9 %**, F1 macro 0,805 |
| Précision « bord du lit » | 46 % | **70,5 %** |
| Une personne de côté, 11 fois (fenêtres pures) | **91,0 ± 3,2 %**, F1 macro 0,827 ± 0,046, précision bord du lit 74,5 % | à faire |
| Taille | quelques centaines de Ko | 313 Ko |
- sub-10 et sub-11 sont plus difficiles que la moyenne ;
- **ablation** : sans les hauteurs −0,181 de F1 ; sans la vitesse verticale −0,081 (rappel « bord du lit » 0,80 → 0,59) ; vitesses −0,043 ; étendue −0,017 ; nombre de points −0,003 ;
- **comparaison juste** (toutes les fenêtres, aucune écartée, même découpage sub-10/11) :
  | | Arbre boosté | PointNet, 3 graines | Équipe (image par image + lissage) |
  |---|---|---|---|
  | Exactitude | 76,3 % | **83,6 ± 2,2 %** | 75,8 % |
  | F1 macro | 0,668 | **0,753 ± 0,029** | — (F1 pondéré 0,770) |
  | Précision « bord du lit » | 33,6 % | **62,1 ± 0,5 %** | — |
  | « debout » pris pour « bord du lit » | 702 | 186 (dernière graine) | — |
- même la plus mauvaise graine de PointNet (81,0 %) dépasse l'arbre boosté : l'écart n'est pas dû au hasard de l'entraînement ;
- l'exactitude de PointNet varie beaucoup d'une époque à l'autre (64 à 87 %) : on garde la dernière époque, sans choisir la meilleure sur le test (ce serait tricher) ;
- l'arbre boosté en « une personne de côté » (toutes fenêtres) : 85,7 ± 2,9 %, F1 macro 0,770 ± 0,034 ; sub-11 est la personne la plus difficile ;
- PointNet est 40 fois plus lent (0,58 ms contre 0,014 ms par fenêtre), ce qui reste négligeable sur un Raspberry Pi.

**3. Le Get Up & Go mesuré à chaque lever (`get_up_go.py`)** : 47 levers, durée radar médiane **2,0 s** contre 2,4 s annotés, erreur absolue médiane 0,5 s, mais **corrélation 0,20** : bon ordre de grandeur, pas encore fiable lever par lever. Ce sont des adultes en bonne santé : on mesure la **précision**, pas le risque.

**Ce que ma simulation exagérait** : je simulais un patient « invisible » (immobile, effacé par le filtre du fouillis fixe) 83 % du temps ; dans mm-ADL, seules **2,9 %** des images sont vides.

## 8 quater. Fonctions reprises du projet de l'équipe (Guardian 60 GHz), à ma façon
| Idée de l'équipe | Ma version | Résultat |
|---|---|---|
| 9 messages vocaux fermés | **Catalogue fermé** FR + EN, message **choisi selon le profil** (vertiges → « restez assis une minute », toilettes, aide à la marche, malaise ; sourd → écran seulement) | testé sur 5 profils |
| Score de risque | **Hendrich II** sur les 30 patients fictifs, Get Up & Go estimé ou **mesuré** | 5/30 à risque élevé (**score minimum** : sexe et dépression non renseignés) |
| Triage micro 15 s | Après une chute : **répond / ne répond pas** ; micro **éteint par défaut** (`sur_evenement`) | silence → « CHUTE SANS RÉPONSE » |
| Inhibition si ≥ 2 cibles | Règle **par mode** : pro → alerte retenue si un soignant est là ; **domicile → on alerte quand même** (le proche n'a pas à surveiller) | visiteur reconnu 83 % du temps ; lever avec soignant : 16 s retenues sur 18 (pro), 18 s d'alerte (domicile) |
| Luxmètre | Nuit / lumière allumée la nuit / jour → veilleuse et volume | logique testée |
| Interface | Streamlit, 4 onglets, réglages enregistrés dans `config.json` | — |

**Limite trouvée sur la 2e personne** : le système garde le visiteur « présent » quelques secondes après son départ. Avec 20 s de mémoire, un lever juste après la sortie de l'infirmière, moment à risque, n'aurait pas été signalé pendant 20 s. J'ai réduit à 10 s. La vraie solution : détecter **la sortie** du soignant (passage à la porte) au lieu de compter des secondes. **Tout ce test est SIMULÉ** (visiteur, patient, chien, ventilateur).

## 8 quinquies. Prédire plus tôt : 3 horizons (`habitudes.py`)
Remarque de l'équipe : « 2 s d'avance, on ne peut rien en faire ». Réponse : chaque horizon a son acteur.
| Horizon | Signal | Qui agit |
|---|---|---|
| Heures | **Habitudes** : heures de lever apprises nuit après nuit, + Hendrich II | Soignant / aidant : passage ou toilettes accompagnées **planifiés** |
| Minutes | **Agitation qui monte** (cartes de contrôle) | Soignant / aidant : a le temps de venir |
| Secondes | Bord du lit, lever (radar) | **Le boîtier seul** : voix « restez assis », veilleuse |

`habitudes.py` (TOUT SIMULÉ) : personne fictive qui se lève vers 3 h ± 20 min, 3 nuits sur 4, dont 30 % de levers **brusques** (sans agitation avant). Le système ne garde que les heures de lever, apprend en ligne (la nuit k n'utilise que les nuits précédentes, au moins 5) et pré-alerte 15 min avant le créneau habituel.

**Premier réglage (seuil 30 %, ± 15 min, 14 nuits) : fragile.** Quand les levers récents sont dispersés, aucune tranche n'atteint le seuil et le créneau **disparaît** (12 % des nuits) : 60 % des levers brusques prévenus seulement (ma première synthèse disait 75 % parce qu'elle oubliait ces nuits).

**Test de sensibilité** (`--sensibilite`, 12 réglages × 3 graines × 80 nuits, mêmes nuits pour tous) :
- **historique 28 nuits** > 14 : plus stable (écart-type plus faible) ;
- **voisinage ± 15 min** > ± 30 : un voisinage large élargit le créneau, la pré-alerte part trop tôt (> 1 h avant le lever) et devient inutile ;
- **réglage retenu : seuil 25 %, ± 15 min, 28 nuits** → **82 ± 2 % des levers brusques prévenus** ≥ 5 min avant, **0,38 pré-alerte inutile par nuit** (contre 76 ± 15 % et 0,39 au départ) ;
- critère de choix : brusques prévenus − 0,5 × pré-alertes inutiles. Le poids 0,5 est un **choix**, à discuter avec des soignants.

**Habitude qui dérive** (`--derive` : le lever avance de 30 min en 3 semaines) : le réglage retenu suit (87 ± 7 % des brusques prévenus). Mais ce test est **trop doux** : une dérive de 30 min reste dans l'horizon d'1 h de la pré-alerte. Un vrai changement (nouveau traitement, nouvelle habitude à 1 h) reste à tester.

L'avance « agitation » sur les levers non brusques (25 min) est **construite par le simulateur** : elle ne prouve rien.

## 8 sexies. Première vraie session « montée lente » (5/12, `protocole.py --montee`)
- 5 min de calme : **0 fausse alerte** ; mouvements rares (1 toutes les 20 s) : **pas d'alerte**, voulu (sommeil normal) ;
- mouvements plus fréquents : alerte ~15 s après leur début ; **avance sur le lever : 154 s** (101 s le 4/12) ;
- le niveau 3 a été déclenché par les **retournements**, pas par la posture assise : assise immobile au bord, puis debout, le mouvement retombe et le niveau **redescend**. Le mouvement dit que ça arrive ; seule la posture (radar à nuage de points) dit que c'est en train d'arriver ;
- test Tobie **non valable** : la chienne n'est pas venue ; les alertes de cette phase viennent des tapotements sur le canapé (vrai mouvement) ;
- défauts trouvés et corrigés :
  - **le micro entendait la voix du PC** (pics à chaque consigne) → micro ignoré pendant que le boîtier parle, + 1 s (`indices.intervalles_voix`, événements `voix_debut/voix_fin` écrits par `protocole.py`) ;
  - **la CUSUM redescendait lentement** après un épisode (~50 s de « hausse » en trop) → remise à zéro après 30 s de calme (`cusum_reset_apres_s`, réglable ; à affiner sur la session du 5/12 : une remise à zéro trop rapide retarderait la détection d'une agitation lente, qui a des pauses) ;
  - **le niveau 3 promettait trop** → sans posture mesurée, il s'appelle « LEVER POSSIBLE (mouvement fort, posture non mesurée) » ;
  - **la voix ne parlait pas** (pyttsx3 absent, erreur silencieuse) → synthèse vocale intégrée de Windows, et un avertissement si aucune voix ne marche ;
- **effet des corrections sur le 5/12** : avance inchangée (154 s, la remise à zéro ne retarde pas la détection de la montée lente) ; plus aucun « son bref » dans les alertes (c'était la voix du PC) ; alertes de la phase Tobie 10 → 0 (c'était surtout la mémoire de la CUSUM, les tapotements seuls ne suffisent plus) ; alertes hors agitation 12 → 9, celles qui restent correspondent au moment où je me rallonge (vrai mouvement) ;
- piste « canapé vide » (`presence.py`, règle fixée à l'avance) : 5/12 → debout 81 % « vide », calme 3 %, mais assise au bord (encore sur le canapé) 67 % et agitation légère 21 % ; 4/12 → la phase **silence**, allongée, jugée 100 % « vide ». Le signal dit « personne allongée près du téléphone », pas « canapé vide », et il dépend de la place du téléphone (référence 0,009 le 5/12, 0,019 le 4/12). **Piste abandonnée** pour l'accéléro seul ; la présence est le rôle du radar.

## 8 septies. Le cas le plus difficile : un animal sur le lit (`tobie.py`, 6/12)
**Enregistrement réel** (phyphox, téléphone au même endroit) : Tobie, 13 kg, saute sur le canapé vide pour une friandise, cherche, s'assoit, se couche, se relève, redescend (54 s).
- énergie (écart-type sur 1 s) : canapé vide 0,0056 ; **Tobie 0,19** (médiane), pics à 0,94. Moi le 5/12 : calme 0,008, retournements 0,023 → Tobie secoue le canapé **~8 fois plus** que moi quand je me retourne.

**Test semi-réel** : vraies vibrations de Tobie **ajoutées** à une vraie phase calme (4/12, allongée immobile). Le montage est artificiel : Tobie enregistrée canapé vide (un corps amortit), autre jour ; la référence du 4/12 est 2 fois plus haute que celle du 5/12 (test plutôt favorable).
| Configuration | Pendant Tobie (54 s) | 1re alerte |
|---|---|---|
| Accéléro seul | **« agitation forte »** 6 périodes sur 11 | 10 s |
| Accéléro + radar, sans règle | « hausse » 8 sur 11 | 15 s |
| + **règle « animal sur le lit »**, chien reconnu 100 % (optimiste) | **calme** 11 sur 11 | aucune |
| + règle, chien reconnu 78 % (taux du suivi SIMULÉ) | calme 10 sur 11 | 50 s, niveau 1 |

Même test sur la session du **5/12** (téléphone au même endroit que pour l'enregistrement de Tobie : le test le plus fidèle) : accéléro seul → « agitation forte » 8 périodes sur 11, 1re alerte à 15 s ; radar sans règle → « hausse » 9 sur 11 ; règle + chien reconnu 100 % → **aucune alerte** ; règle + chien reconnu 78 % → « hausse » 6 sur 11 (1re alerte à 25 s). **Les chiffres publiés sont ceux du 5/12.**

**Règle « animal sur le lit »** (`fusion.py`), sur le modèle de « parole ≠ agitation » : si le suivi radar voit un animal bouger ET la personne immobile (z radar < 2), l'accéléro ne compte pas pour la période. Si la personne bouge aussi, la règle ne s'applique pas : une vraie agitation n'est pas masquée.

**Option de configuration** `animal_sur_le_lit` : aucun / chat / chien (onglet Administration). Avec un animal :
- radar refusé → avertissement au démarrage (« accéléro seul : fausses alertes probables, radar fortement conseillé ») ;
- l'alerte aux niveaux 1-2 ajoute « Un chien dort sur le lit : le mouvement peut venir de lui ».

**Exploration sans radar** (1 enregistrement de chien, 72 fenêtres de mouvement de moi le 4/12) :
- l'**énergie** ne sépare pas (AUC 0,50 : le 4/12 je bougeais aussi fort que Tobie) ;
- le **centre de gravité du spectre** sépare bien : Tobie 14 Hz (médiane), moi 8 Hz, **AUC 0,90** — les pattes frappent, un corps roule ;
- **mais** biais majeur : Tobie a été enregistrée canapé vide ; une personne allongée amortit justement les hautes fréquences. Un seul chien, une seule personne, deux jours différents. **Piste prometteuse, rien de prouvé** : à refaire avec Tobie qui me rejoint pendant que je suis allongée.

## 9. Mise en route
```powershell
pip install -r requirements.txt
python protocole.py --phyphox http://IP:8080 [--audio-test] [--rapide]   # enregistrer
python analyse_rapide.py data\session_X                                  # vérifier
python run_session.py data\session_X                                     # chaîne complète, mode domicile
python run_session.py data\session_X --mode pro --patient P006 --v2      # mode HAD + module V2
python run_session.py data\session_X --sans micro                        # refus du micro
python run_session.py data\session_X --parler                            # avec la voix Windows
python simulateur.py data\session_X --nuits 20                           # nuits simulées
python mots.py data\session_X\test_mots.wav                              # mots-clés (Vosk)
python make_video.py data\session_X                                      # vidéo de démo
python ia.py data\session_X                                              # anomalies + classifieur + export ESP32
python llm.py --patient P006 --niveau 3                                  # test du LLM local (Ollama)
python run_session.py data\session_X --mode pro --patient P006 --v2 --llm   # chaîne avec LLM
python posture.py                                                        # test posture en direct
python protocole.py --phyphox http://IP:8080 --posture                   # session courte avec posture
python protocole.py --phyphox http://IP:8080 --montee                    # 12 min : agitation qui monte, lever, Tobie
streamlit run interface.py                                               # interface 4 onglets
python lumiere.py --phyphox http://IP:8080                               # luxmètre (expérience « Lumière »)
python triage.py --simule silence                                        # vérification après chute
python hendrich.py                                                       # Hendrich II, 30 patients fictifs
python suivi.py data\session_X --visites --regle pro --sans-video       # 2e personne (SIMULÉ)
python tobie.py data\tobie_20261206\accel_phyphox.csv data\session_20261204_011649   # chien sur le lit (semi-réel)
python habitudes.py data\session_X [--sensibilite] [--derive]          # habitudes de lever (SIMULÉ)
python avance_lever.py ; python get_up_go.py                             # mm-ADL réel
python classif_posture.py --toutes-fenetres ; python pointnet_posture.py --toutes-fenetres --graines 3
```

## 10. Prochaines étapes
- Brancher le **vrai radar** de l'équipe, sur le même format.
- **Détecter la sortie du soignant** (porte) plutôt qu'une mémoire de 10 s.
- **Vrai enregistrement** : longue phase calme, agitation qui monte lentement sur 3 à 5 min, lever ; posture réelle au lieu de SIMULÉE.
- **Mode direct** : la même chaîne en temps réel, et non plus en rejeu.
- **IA embarquée sur Raspberry Pi** :
  - mots-clés (Vosk) ;
  - classification des sons (YAMNet) ;
  - voix naturelle hors ligne (Piper) ;
  - petit LLM local pour un dialogue apaisant encadré.
- **Tests sur de vraies nuits, dans un lit**, puis avec des soignants.
- **Choisir l'intervention qui apaise *cette* personne** par apprentissage (bandit contextuel).
