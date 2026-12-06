"""Reconnaissance de MOTS-CLÉS (liste fermée) avec Vosk, hors ligne, sur CPU.

Le modèle reçoit une grammaire = la liste des mots + "[unk]" : il ne peut RIEN produire d'autre.
=> on ne transcrit pas les conversations (argument vie privée).

Installation (une fois) :
  pip install vosk
  Télécharger le petit modèle français sur https://alphacephei.com/vosk/models
  (vosk-model-small-fr-..., ~40 Mo), le dézipper dans  models/vosk-fr

Usage :
  python mots.py data/session_20261204_011649/test_mots.wav      -> évalue le test d'hier soir
  python mots.py --direct                                           -> écoute le micro et affiche les mots
"""
import argparse
import json
import sys
import wave

MOTS_TEST = ["tomate", "parapluie", "j'ai soif", "toilettes", "oui", "non"]
DUREE_MOT_S, DUREE_PHRASES_S = 12, 30      # découpage du protocole guidé


def recon(modele, fs, mots):
    from vosk import KaldiRecognizer
    r = KaldiRecognizer(modele, fs, json.dumps(mots + ["[unk]"], ensure_ascii=False))
    r.SetWords(True)
    return r


def _mots(res_json):
    return [w for w in json.loads(res_json).get("result", []) if w.get("word") != "[unk]"]


def assembler(trouves, mots, conf_min=0.8, ecart_max_s=0.8):
    """Post-traitement anti-fausses détections :
    - une expression de plusieurs mots (« j'ai soif ») n'est validée que si TOUS ses mots
      arrivent dans l'ordre, à moins de 0,8 s d'écart (sinon « j'ai » seul ou « ce soir » -> « soif »)
    - on ignore les détections peu sûres (confiance < 0,8)"""
    trouves = [x for x in trouves if x.get("conf", 1) >= conf_min]
    multi = {tuple(m.split()): m for m in mots if " " in m}
    seuls = {m for m in mots if " " not in m}
    res, i = [], 0
    while i < len(trouves):
        pris = False
        for seq, nom in multi.items():
            bloc = trouves[i:i + len(seq)]
            if (len(bloc) == len(seq) and tuple(x["word"] for x in bloc) == seq
                    and all(bloc[j + 1]["start"] - bloc[j]["end"] <= ecart_max_s for j in range(len(bloc) - 1))):
                res.append({"word": nom, "start": bloc[0]["start"], "conf": min(x.get("conf", 1) for x in bloc)})
                i += len(seq); pris = True; break
        if not pris:
            if trouves[i]["word"] in seuls:
                res.append(trouves[i])
            i += 1
    return res


def evaluer_wav(chemin, modele_dir, mots):
    from vosk import Model
    m = Model(modele_dir)
    w = wave.open(chemin, "rb")
    fs = w.getframerate()
    r = recon(m, fs, mots)
    trouves = []
    while True:
        data = w.readframes(4000)
        if not data:
            break
        if r.AcceptWaveform(data):
            trouves += _mots(r.Result())
    trouves += _mots(r.FinalResult())
    brut = len(trouves)
    trouves = assembler(trouves, mots)
    print(f"(détections brutes : {brut} -> après assemblage des expressions et seuil de confiance : {len(trouves)})")
    # segment attendu selon l'instant (le wav ne contient que les phases de test, mises bout à bout)
    def attendu(t):
        k = int(t // DUREE_MOT_S)
        return MOTS_TEST[k] if k < len(MOTS_TEST) else "phrases_sans_mot"
    print(f"{'t (s)':>6}  {'reconnu':12} {'confiance':>9}  attendu")
    for x in trouves:
        print(f"{x['start']:6.1f}  {x['word']:12} {x.get('conf', 0):9.2f}  {attendu(x['start'])}")
    # bilan : pour chaque mot, combien de fois reconnu dans SON segment (sur 3 dits)
    print("\n=== BILAN ===")
    tot_ok = 0
    for mot in MOTS_TEST:
        n = min(3, sum(1 for x in trouves if attendu(x["start"]) == mot and x["word"] == mot))
        tot_ok += n
        print(f"  {mot:12} reconnu {n}/3")
    faux_phrases = [x["word"] for x in trouves if attendu(x["start"]) == "phrases_sans_mot"]
    faux_autres = [x["word"] for x in trouves if attendu(x["start"]) in MOTS_TEST
                   and x["word"] != attendu(x["start"])]
    print(f"  Taux de reconnaissance : {tot_ok}/{3 * len(MOTS_TEST)}")
    print(f"  Fausses détections dans les phrases ordinaires : {len(faux_phrases)} {faux_phrases}")
    print(f"  Confusions entre mots : {len(faux_autres)} {faux_autres}")


def direct(modele_dir, mots):
    import sounddevice as sd
    from vosk import Model
    fs = 16000
    r = recon(Model(modele_dir), fs, mots)
    print("Écoute... (Ctrl+C pour arrêter). Aucun son n'est enregistré.")
    with sd.RawInputStream(samplerate=fs, blocksize=8000, dtype="int16", channels=1) as flux:
        while True:
            data, _ = flux.read(8000)
            if r.AcceptWaveform(bytes(data)):
                for x in assembler(_mots(r.Result()), mots):
                    print(f"  ✔ {x['word']}  (confiance {x.get('conf', 0):.2f})")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("wav", nargs="?")
    ap.add_argument("--modele", default="models/vosk-fr")
    ap.add_argument("--direct", action="store_true")
    ap.add_argument("--produit", action="store_true", help="utilise les vrais mots du produit (config.json)")
    a = ap.parse_args()
    cfg = json.load(open("config.json", encoding="utf-8"))
    mots = cfg["mots_cles_produit"] if a.produit else MOTS_TEST
    if a.direct:
        direct(a.modele, mots)
    elif a.wav:
        evaluer_wav(a.wav, a.modele, mots)
    else:
        sys.exit("donne un fichier .wav ou --direct")
