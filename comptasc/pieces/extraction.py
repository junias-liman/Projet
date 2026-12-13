"""Extraction des champs d'une pièce (facture, reçu, bordereau, fiche de caisse).

Deux moteurs, choisis par le réglage COMPTASC_EXTRACTION :

* « texte » : lit le texte des PDF numériques avec pypdf et applique des règles
  (expressions régulières). Gratuit et hors ligne, mais ne lit pas les photos.
* « claude » : envoie l'image ou le PDF à l'API Claude, qui lit aussi les photos,
  le manuscrit et les tampons. Nécessite la variable ANTHROPIC_API_KEY.

Chaque moteur renvoie un dict ``{"champs": {...}, "confiance": {...}, "texte": str, "moteur": str}``.
Les champs absents valent None ; le comptable les complète à l'écran de vérification.
"""

import base64
import json
import logging
import re
import unicodedata
from datetime import date
from decimal import Decimal, InvalidOperation

from django.conf import settings

logger = logging.getLogger(__name__)

CHAMPS = [
    "type_piece",
    "date_piece",
    "numero",
    "tiers_nom",
    "tiers_identifiant",
    "montant_ht",
    "montant_tva",
    "montant_ttc",
    "taux_tva",
    "devise",
    "mode_paiement",
    "libelle",
]

MOIS = {
    "janvier": 1, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6,
    "juillet": 7, "aout": 8, "septembre": 9, "octobre": 10, "novembre": 11, "decembre": 12,
}


def _sans_accents(texte):
    return unicodedata.normalize("NFKD", texte or "").encode("ascii", "ignore").decode()


# --- Lecture des nombres et des dates -----------------------------------------

def lire_montant(brut):
    """Convertit « 1 250 000 », « 1.250.000 », « 12 500,50 » ou « 12,500.00 » en Decimal."""
    if brut is None:
        return None
    s = re.sub(r"[^\d,.\s]", "", str(brut)).strip()
    s = re.sub(r"\s+", "", s)
    if not s or not re.search(r"\d", s):
        return None
    if "," in s and "." in s:
        # Le dernier séparateur est celui des décimales.
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        entier, _, dec = s.rpartition(",")
        s = f"{entier.replace(',', '')}.{dec}" if len(dec) in (1, 2) else s.replace(",", "")
    elif "." in s:
        entier, _, dec = s.rpartition(".")
        s = f"{entier.replace('.', '')}.{dec}" if len(dec) in (1, 2) else s.replace(".", "")
    try:
        return Decimal(s)
    except InvalidOperation:
        return None


def lire_date(texte):
    """Trouve la première date plausible : 14/11/2026, 14-11-26, 14 novembre 2026."""
    t = _sans_accents(texte).lower()
    for m in re.finditer(r"\b(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{2,4})\b", t):
        j, mo, a = (int(x) for x in m.groups())
        if a < 100:
            a += 2000
        try:
            return date(a, mo, j)
        except ValueError:
            continue
    m = re.search(r"\b(\d{1,2})\s+(" + "|".join(MOIS) + r")\s+(\d{4})\b", t)
    if m:
        try:
            return date(int(m.group(3)), MOIS[m.group(2)], int(m.group(1)))
        except ValueError:
            pass
    return None


NOMBRE = r"(\d{1,3}(?:[ .,  ]\d{3})+(?:[,.]\d{1,2})?|\d+(?:[,.]\d{1,2})?)"


def _montant_apres(motifs, lignes, exclure=()):
    """Cherche, ligne par ligne, le dernier montant d'une ligne qui contient un des motifs."""
    for ligne in lignes:
        l_norm = _sans_accents(ligne).lower()
        if any(re.search(m, l_norm) for m in exclure):
            continue
        if any(re.search(m, l_norm) for m in motifs):
            nombres = re.findall(NOMBRE, ligne.replace("%", " % "))
            # Ignore un taux (« 18 % ») pour garder le montant.
            nombres = [n for n in nombres if not re.search(re.escape(n) + r"\s*%", ligne)]
            if nombres:
                valeur = lire_montant(nombres[-1])
                if valeur is not None:
                    return valeur
    return None


def analyser_texte(texte):
    """Applique les règles au texte d'une pièce. Renvoie (champs, confiance)."""
    lignes = [l.strip() for l in (texte or "").splitlines() if l.strip()]
    t = _sans_accents(texte).lower()
    champs = dict.fromkeys(CHAMPS)
    confiance = {}

    if "bordereau" in t:
        champs["type_piece"] = "bordereau"
    elif re.search(r"(fiche|bon|piece) de caisse", t):
        champs["type_piece"] = "fiche_caisse"
    elif re.search(r"\brecu\b", t):
        champs["type_piece"] = "recu"
    else:
        champs["type_piece"] = "facture"
    confiance["type_piece"] = 0.8 if re.search(r"facture|recu|bordereau|caisse", t) else 0.4

    champs["date_piece"] = lire_date(texte)
    confiance["date_piece"] = 0.85 if champs["date_piece"] else 0.0

    m = re.search(
        r"\b(?:n\s?°|n[o°º]\.?|num[ée]ro|num\.|r[ée]f\.?)\s*[:#]?\s*([A-Z0-9][A-Z0-9\-/_.]{1,30})",
        texte or "",
        re.IGNORECASE,
    )
    if m:
        champs["numero"] = m.group(1).rstrip(".")
        confiance["numero"] = 0.75
    else:
        confiance["numero"] = 0.0

    m = re.search(r"\b(NIF|NCC|NINEA|IFU|NIU|RCCM|CC)\s*[:°n.]*\s*([A-Z0-9][A-Z0-9\-/ ]{3,25})", _sans_accents(texte))
    if m:
        champs["tiers_identifiant"] = f"{m.group(1)} {m.group(2).strip()}"
        confiance["tiers_identifiant"] = 0.7

    if lignes:
        # Le nom du fournisseur est souvent en tête de pièce.
        candidat = next((l for l in lignes[:5] if not re.match(r"^(facture|recu|bordereau|date|n[°o])", _sans_accents(l).lower())), lignes[0])
        champs["tiers_nom"] = candidat[:200]
        confiance["tiers_nom"] = 0.5

    champs["montant_ht"] = _montant_apres([r"total\s*h\.?t", r"montant\s*h\.?t", r"\bh\.?t\.?\b"], lignes)
    champs["montant_tva"] = _montant_apres([r"\btva\b", r"\bt\.v\.a\b"], lignes)
    champs["montant_ttc"] = _montant_apres(
        [r"\bt\.?t\.?c\b", r"net a payer", r"total a payer", r"montant total"], lignes
    ) or _montant_apres([r"^total\b", r"\bmontant\b"], lignes, exclure=[r"\bh\.?t\b", r"\btva\b"])
    for champ in ("montant_ht", "montant_tva", "montant_ttc"):
        confiance[champ] = 0.7 if champs[champ] is not None else 0.0

    m = re.search(r"(?:tva|t\.v\.a)[^\n%]{0,20}?(\d{1,2}(?:[,.]\d{1,2})?)\s*%", t) or re.search(
        r"(\d{1,2}(?:[,.]\d{1,2})?)\s*%", t
    )
    if m:
        champs["taux_tva"] = lire_montant(m.group(1))
        confiance["taux_tva"] = 0.7
    elif "exonere" in t:
        champs["taux_tva"] = Decimal("0")
        confiance["taux_tva"] = 0.7

    if re.search(r"fcfa|f cfa|xof|xaf|\bcfa\b", t):
        champs["devise"] = "XAF" if "xaf" in t else "XOF"
    elif "eur" in t or "€" in (texte or ""):
        champs["devise"] = "EUR"

    if re.search(r"especes|cash|comptant", t):
        champs["mode_paiement"] = "especes"
    elif re.search(r"orange money|mtn|momo|wave|moov money|mobile money|flooz", t):
        champs["mode_paiement"] = "mobile_money"
    elif re.search(r"cheque", t):
        champs["mode_paiement"] = "cheque"
    elif re.search(r"virement", t):
        champs["mode_paiement"] = "virement"

    return champs, confiance


# --- Moteurs -------------------------------------------------------------------

def texte_pdf(chemin):
    try:
        from pypdf import PdfReader

        lecteur = PdfReader(chemin)
        return "\n".join((page.extract_text() or "") for page in lecteur.pages)
    except Exception:  # PDF illisible ou scanné sans couche texte
        logger.exception("Lecture du PDF impossible : %s", chemin)
        return ""


def extraire_par_texte(chemin, nom_fichier):
    texte = texte_pdf(chemin) if nom_fichier.lower().endswith(".pdf") else ""
    champs, confiance = analyser_texte(texte)
    if not texte.strip():
        champs = dict.fromkeys(CHAMPS)
        confiance = {}
    return {"champs": champs, "confiance": confiance, "texte": texte, "moteur": "texte"}


SCHEMA_CLAUDE = {
    "type": "object",
    "properties": {
        "type_piece": {"type": "string", "enum": ["facture", "recu", "bordereau", "fiche_caisse", "autre"]},
        "date_piece": {"type": ["string", "null"], "description": "Date de la pièce au format AAAA-MM-JJ"},
        "numero": {"type": ["string", "null"]},
        "tiers_nom": {"type": ["string", "null"], "description": "Nom du fournisseur (ou du client pour une vente)"},
        "tiers_identifiant": {"type": ["string", "null"], "description": "NIF, NCC, NINEA, IFU… avec son sigle"},
        "montant_ht": {"type": ["number", "null"]},
        "montant_tva": {"type": ["number", "null"]},
        "montant_ttc": {"type": ["number", "null"]},
        "taux_tva": {"type": ["number", "null"], "description": "Taux en pourcentage, par exemple 18 ou 19.25"},
        "devise": {"type": ["string", "null"], "description": "Code ISO : XOF, XAF, EUR…"},
        "mode_paiement": {
            "type": ["string", "null"],
            "enum": ["especes", "cheque", "virement", "mobile_money", "carte", None],
        },
        "libelle": {"type": ["string", "null"], "description": "Objet de la dépense en quelques mots"},
        "texte": {"type": "string", "description": "Transcription du texte lisible de la pièce"},
        "confiance": {
            "type": "object",
            "description": "Indice de confiance de 0 à 1 pour chaque champ lu",
            "properties": {c: {"type": "number"} for c in CHAMPS},
            "required": CHAMPS,
            "additionalProperties": False,
        },
    },
    "required": CHAMPS + ["texte", "confiance"],
    "additionalProperties": False,
}

CONSIGNE_CLAUDE = (
    "Tu lis une pièce comptable d'une PME d'Afrique francophone, le plus souvent au Sénégal "
    "(espace OHADA, SYSCOHADA, identifiant fiscal NINEA, TVA 18 %) : "
    "facture, reçu, bordereau ou fiche de caisse, imprimée ou manuscrite. "
    "Extrais les champs demandés tels qu'ils figurent sur la pièce, sans inventer : "
    "mets null pour un champ absent ou illisible et baisse sa confiance. "
    "Les montants sont des nombres sans séparateur de milliers (1 250 000 FCFA -> 1250000). "
    "Si la pièce ne montre que le total, mets-le dans montant_ttc."
)

TYPES_IMAGE = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp", ".gif": "image/gif"}


def extraire_par_claude(chemin, nom_fichier):
    import anthropic

    extension = "." + nom_fichier.lower().rsplit(".", 1)[-1]
    with open(chemin, "rb") as f:
        donnees = base64.standard_b64encode(f.read()).decode("utf-8")
    if extension == ".pdf":
        bloc = {"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": donnees}}
    elif extension in TYPES_IMAGE:
        bloc = {"type": "image", "source": {"type": "base64", "media_type": TYPES_IMAGE[extension], "data": donnees}}
    else:
        raise ValueError(f"Format non pris en charge : {nom_fichier}")

    client = anthropic.Anthropic()
    reponse = client.beta.messages.create(
        model=settings.COMPTASC_CLAUDE_MODEL,
        max_tokens=16000,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        output_config={"effort": "medium", "format": {"type": "json_schema", "schema": SCHEMA_CLAUDE}},
        messages=[{"role": "user", "content": [bloc, {"type": "text", "text": CONSIGNE_CLAUDE}]}],
    )
    if reponse.stop_reason == "refusal":
        raise RuntimeError("Le service d'extraction a refusé de lire cette pièce.")
    texte_json = next(b.text for b in reponse.content if b.type == "text")
    brut = json.loads(texte_json)

    champs = {c: brut.get(c) for c in CHAMPS}
    if champs["date_piece"]:
        try:
            champs["date_piece"] = date.fromisoformat(champs["date_piece"])
        except ValueError:
            champs["date_piece"] = lire_date(champs["date_piece"])
    for c in ("montant_ht", "montant_tva", "montant_ttc", "taux_tva"):
        if champs[c] is not None:
            champs[c] = Decimal(str(champs[c]))
    return {"champs": champs, "confiance": brut.get("confiance", {}), "texte": brut.get("texte", ""), "moteur": "claude"}


MOTEURS = {"texte": extraire_par_texte, "claude": extraire_par_claude}


def extraire(chemin, nom_fichier, moteur=None):
    """Lance le moteur choisi ; retombe sur le moteur « texte » en cas d'erreur."""
    moteur = moteur or settings.COMPTASC_EXTRACTION
    fonction = MOTEURS.get(moteur, extraire_par_texte)
    try:
        return fonction(chemin, nom_fichier)
    except Exception as erreur:
        logger.exception("Échec du moteur %s sur %s", moteur, nom_fichier)
        resultat = extraire_par_texte(chemin, nom_fichier)
        resultat["erreur"] = str(erreur)
        return resultat
