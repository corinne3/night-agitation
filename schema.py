"""Format commun : une ligne JSON par mesure (fichier .jsonl).

{"ts": 1764803200.12, "source": "accel|micro|radar|protocole",
 "type": "mesure|evenement|phase", "indice": 0.42, "evenement": null,
 "niveau": null, "confiance": null, "valeurs": {...}}

- ts      : horloge commune, secondes Unix (time.time())
- indice  : valeur principale du capteur (énergie de mouvement, niveau sonore...)
- valeurs : détails libres propres au capteur
"""
import json
import threading
import time


def maintenant():
    return time.time()


def mesure(source, type_="mesure", indice=None, evenement=None, niveau=None,
           confiance=None, valeurs=None, ts=None):
    return {"ts": round(ts if ts is not None else maintenant(), 3), "source": source,
            "type": type_, "indice": indice, "evenement": evenement,
            "niveau": niveau, "confiance": confiance, "valeurs": valeurs or {}}


class EcrivainJsonl:
    """Écriture thread-safe d'un fichier .jsonl."""

    def __init__(self, chemin):
        self.f = open(chemin, "a", encoding="utf-8")
        self.lock = threading.Lock()
        self.n = 0

    def ecrire(self, d):
        with self.lock:
            self.f.write(json.dumps(d, ensure_ascii=False) + "\n")
            self.f.flush()
            self.n += 1

    def fermer(self):
        self.f.close()


def lire_jsonl(chemin):
    with open(chemin, encoding="utf-8") as f:
        return [json.loads(l) for l in f if l.strip()]
