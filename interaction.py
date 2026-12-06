"""Interaction avec la personne : choisir quoi lui dire (ou montrer), et le dire.

- Voix de synthèse hors ligne : pyttsx3 (utilise la voix française de Windows), sinon affichage.
- Patient sourd : pas de voix, une lumière douce (simulée à l'écran).
- AI Act : la personne est informée qu'il s'agit d'une voix automatique (1er message de la nuit).
- Petit dialogue : une question, puis la réponse reconnue par mots-clés (voir mots.py).
"""


# ---------------------------------------------------------------------------------------------
# CATALOGUE FERMÉ de messages au patient (déterministe : jamais généré par un LLM).
# Le message est CHOISI selon le niveau ET le profil (idée reprise du projet de l'équipe).
# Règle : aucune information de santé n'est dite ni affichée (pas de « traitement sédatif » à l'écran,
# visible par les visiteurs).
# ---------------------------------------------------------------------------------------------
CATALOGUE = {
    "fr": {
        "RASSURER": "Il fait nuit, vous êtes {lieu}. Tout va bien. Restez allongé et détendez-vous.",
        "REORIENTER": "Bonsoir. Vous êtes {lieu}, il fait nuit. Vous êtes en sécurité. Restez au lit, tout va bien.",
        "ATTENDRE_AIDE": "Je préviens quelqu'un, qui va venir vous aider. Restez allongé, s'il vous plaît.",
        "RESTER_ASSIS": "Restez assis au bord du lit, ne vous levez pas seul. Quelqu'un arrive.",
        "DOUCEMENT_ASSIS": "Doucement. Restez assis une minute au bord du lit avant de vous lever. Quelqu'un arrive.",
        "TOILETTES": "Ne vous précipitez pas seul aux toilettes. Quelqu'un a été prévenu et arrive tout de suite.",
        "AIDE_MARCHE": "Ne vous levez pas sans votre {aide}. Restez assis, quelqu'un arrive.",
        "MALAISE": "Est-ce que vous vous sentez bien ? Quelqu'un a été prévenu et arrive.",
        "CHUTE_QUESTION": "M'entendez-vous ? Avez-vous mal ? Répondez oui ou non. Quelqu'un a été prévenu.",
        "ECRAN_SOURD": "IL FAIT NUIT — RESTEZ AU LIT — QUELQU'UN ARRIVE",
        "ECRAN_CHUTE_SOURD": "L'AIDE ARRIVE — PARLEZ OU FAITES UN SIGNE",
        "INTRO": "Ceci est un message automatique. ",
    },
    "en": {
        "RASSURER": "It is night time, you are {lieu}. Everything is fine. Stay in bed and relax.",
        "REORIENTER": "Good evening. You are {lieu}, it is night time. You are safe. Stay in bed, all is well.",
        "ATTENDRE_AIDE": "I am letting someone know, they are coming to help you. Please stay in bed.",
        "RESTER_ASSIS": "Stay seated on the edge of the bed, do not get up alone. Someone is coming.",
        "DOUCEMENT_ASSIS": "Slowly. Stay seated on the edge of the bed for one minute before standing up. Someone is coming.",
        "TOILETTES": "Do not rush to the bathroom alone. Someone has been told and is coming right away.",
        "AIDE_MARCHE": "Do not get up without your {aide}. Stay seated, someone is coming.",
        "MALAISE": "Are you feeling all right? Someone has been told and is on the way.",
        "CHUTE_QUESTION": "Can you hear me? Are you hurt? Answer yes or no. Someone has been told.",
        "ECRAN_SOURD": "IT IS NIGHT — STAY IN BED — SOMEONE IS COMING",
        "ECRAN_CHUTE_SOURD": "HELP IS COMING — SPEAK OR WAVE",
        "INTRO": "This is an automated message. ",
    },
}
LIEUX = {"fr": {"chez vous": "chez vous", "à l'hôpital": "à l'hôpital"},
         "en": {"chez vous": "at home", "à l'hôpital": "in hospital"}}
AIDES_EN = {"canne": "cane", "déambulateur": "walker", "deambulateur": "walker", "béquilles": "crutches"}


def choisir_message(niveau, profil, langue="fr", premier=False, chute=False):
    """Renvoie (identifiant du message, texte à dire ou '' si sourd, texte pour l'écran du boîtier)."""
    s = profil.get("signes") or {}
    if niveau == 0 and not chute:
        return "SILENCE", "", ""
    if chute:
        ident = "CHUTE_QUESTION"
    elif s.get("malaise_possible") and niveau >= 2:
        ident = "MALAISE"
    elif niveau == 1:
        ident = "REORIENTER" if s.get("confusion") else "RASSURER"
    elif niveau == 2:
        ident = "ATTENDRE_AIDE"
    else:                                           # niveau 3 : lever probable -> le message le plus utile
        aide = (profil.get("aide_marche") or "").lower()
        if s.get("vertiges_au_lever"):
            ident = "DOUCEMENT_ASSIS"
        elif s.get("se_leve_toilettes"):
            ident = "TOILETTES"
        elif aide and aide not in ("aucune", "autonome"):
            ident = "AIDE_MARCHE"
        else:
            ident = "RESTER_ASSIS"
    C = CATALOGUE.get(langue, CATALOGUE["fr"])
    aide = (profil.get("aide_marche") or "").lower()
    if langue == "en":
        aide = AIDES_EN.get(aide, "walking aid")
    texte = C[ident].format(lieu=LIEUX.get(langue, LIEUX["fr"]).get(profil.get("lieu", "chez vous"), "chez vous"),
                            aide=aide or "aide à la marche")
    if premier:
        texte = C["INTRO"] + texte
    ecran = (C["ECRAN_CHUTE_SOURD"] if chute else C["ECRAN_SOURD"]) if profil.get("audition") == "sourde" else texte
    voix = "" if profil.get("audition") == "sourde" else texte
    return ident, voix, ecran


def message(niveau, profil, premier=False, langue="fr"):
    """Compatibilité : renvoie seulement le texte (voix, ou écran si patient sourd)."""
    ident, voix, ecran = choisir_message(niveau, profil, langue, premier)
    return voix or ecran


def question_dialogue(profil):
    habit = (profil.get("habitudes") or "").lower()
    v2 = profil.get("v2") or {}
    if "toilettes" in habit or any("uriner" in h.lower() for h in v2.get("hypotheses", [])):
        return "Avez-vous besoin d'aller aux toilettes ?"
    return "Avez-vous besoin de quelque chose ?"


def reponse_dialogue(mot):
    return {"oui": "D'accord. Quelqu'un arrive pour vous accompagner. Restez assis en attendant.",
            "toilettes": "D'accord. Quelqu'un arrive pour vous accompagner. Restez assis en attendant.",
            "non": "Très bien. Rallongez-vous tranquillement, tout va bien."}.get(mot, "")


def choisir_modalite(profil):
    return "lumiere" if profil.get("audition") == "sourde" else "voix"


class Voix:
    """Voix hors ligne. Sous Windows : la synthèse vocale intégrée (System.Speech, via PowerShell), sans rien installer.
    Sinon : pyttsx3. Si aucune voix ne marche, le dit clairement (au lieu de se taire)."""

    def __init__(self, actif=True, langue="fr"):
        self.moteur, self.windows, self.langue = None, False, langue
        if not actif:
            return
        import platform
        import shutil
        if platform.system() == "Windows" and shutil.which("powershell"):
            self.windows = True
            return
        try:
            import pyttsx3
            self.moteur = pyttsx3.init()
            cle = ("fr", "french") if langue == "fr" else ("en", "english")
            for v in self.moteur.getProperty("voices"):
                if cle[0] in (v.id + v.name).lower() or cle[1] in v.name.lower():
                    self.moteur.setProperty("voice", v.id); break
            self.moteur.setProperty("rate", 150)
        except Exception as e:
            print(f"  ⚠ VOIX INDISPONIBLE ({e}) : les consignes seront seulement écrites à l'écran")

    def _windows(self, texte):
        import subprocess
        culture = "fr-FR" if self.langue == "fr" else "en-US"
        t = texte.replace("'", "''")
        script = ("Add-Type -AssemblyName System.Speech; $s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                  f"try {{ $s.SelectVoiceByHints('NotSet', 'NotSet', 0, [Globalization.CultureInfo]'{culture}') }} catch {{}}; "
                  f"$s.Volume = 100; $s.Rate = -1; $s.Speak('{t}')")
        r = subprocess.run(["powershell", "-NoProfile", "-Command", script], capture_output=True, text=True)
        if r.returncode != 0:
            print(f"  ⚠ voix Windows en échec : {r.stderr.strip()[:200]}")

    def dire(self, texte, modalite="voix"):
        if modalite == "lumiere":
            print(f"   💡 [LUMIÈRE DOUCE allumée — patient sourd] ({texte})")
            return
        print(f"   🔊 « {texte} »")
        if not texte:
            return
        if self.windows:
            self._windows(texte)
        elif self.moteur:
            self.moteur.say(texte); self.moteur.runAndWait()
