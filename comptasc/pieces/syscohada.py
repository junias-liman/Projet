"""Règles SYSCOHADA simples : compte proposé, classement automatique, écritures.

Ces règles donnent une première proposition que le comptable confirme. Les numéros
de comptes suivent le plan SYSCOHADA révisé ; ils sont à relire par un comptable
avant la mise en production.
"""

import re
import unicodedata

# Comptes de tiers et de trésorerie
COMPTE_FOURNISSEURS = "401"
COMPTE_CLIENTS = "411"
COMPTE_TVA_RECUPERABLE = "4452"  # État, TVA récupérable sur achats
COMPTE_TVA_FACTUREE = "4431"  # État, TVA facturée sur ventes
COMPTE_BANQUE = "521"
COMPTE_CAISSE = "571"
COMPTE_VENTES = "701"
COMPTE_ACHAT_DEFAUT = "605"  # Autres achats

# Mots-clés -> compte de charge proposé. Le premier mot trouvé l'emporte.
MOTS_CLES_COMPTES = [
    (("electricite", "cie", "senelec", "eneo", "sbee", "ceet", "nigelec"), "6052", "Électricité"),
    (("eau", "sen'eau", "seneau", "sodeci", "sde", "camwater", "soneb", "tde"), "6051", "Eau"),
    (("carburant", "essence", "gasoil", "gazole", "station", "total energies", "totalenergies", "shell", "oryx", "elton", "star oil", "edk"), "6053", "Carburant et autres énergies"),
    (("fourniture de bureau", "papeterie", "librairie", "cartouche", "ramette", "stylo"), "6055", "Fournitures de bureau"),
    (("loyer", "location", "bail"), "622", "Locations"),
    (("entretien", "reparation", "maintenance", "garage", "vidange"), "624", "Entretien et réparations"),
    (("assurance",), "625", "Primes d'assurance"),
    (("publicite", "annonce", "impression", "imprimerie"), "627", "Publicité"),
    (("telephone", "internet", "sonatel", "orange", "expresso", "free", "mtn", "moov", "airtel", "wifi", "recharge"), "628", "Télécommunications"),
    (("frais bancaires", "agios", "commission bancaire"), "631", "Frais bancaires"),
    (("transport", "taxi", "billet", "voyage", "fret", "transit"), "618", "Autres frais de transport"),
    (("marchandise", "grossiste", "achat pour revente"), "601", "Achats de marchandises"),
]


def _normaliser(texte):
    texte = unicodedata.normalize("NFKD", texte or "").encode("ascii", "ignore").decode()
    return f" {texte.lower()} "


def proposer_compte(texte, tiers=None, type_journal=None):
    """Renvoie (compte, raison) pour une pièce.

    1. Le compte retenu la dernière fois pour ce tiers (apprentissage).
    2. Un mot-clé reconnu dans le texte ou le nom du tiers.
    3. Le compte par défaut du type de journal.
    """
    if tiers is not None and tiers.compte_defaut:
        return tiers.compte_defaut, f"Compte habituel de {tiers.nom}"
    if type_journal == "vente":
        return COMPTE_VENTES, "Journal des ventes"
    cible = _normaliser(" ".join(filter(None, [texte, tiers.nom if tiers else ""])))
    for mots, compte, libelle in MOTS_CLES_COMPTES:
        if any(re.search(r"\b" + re.escape(_normaliser(m).strip()) + r"\b", cible) for m in mots):
            return compte, libelle
    return COMPTE_ACHAT_DEFAUT, "Autres achats (par défaut)"


def choisir_type_journal(type_piece, mode_paiement):
    """Classement automatique : renvoie le type de journal conseillé."""
    if type_piece == "bordereau":
        return "bordereau"
    if type_piece == "fiche_caisse" or mode_paiement == "especes":
        return "caisse"
    if mode_paiement in {"virement", "cheque", "carte"} and type_piece == "recu":
        return "banque"
    return "achat"


def ecritures(piece):
    """Écritures comptables d'une pièce : liste de dicts (compte, libellé, débit, crédit).

    Achat : charge HT au débit, TVA récupérable au débit, tiers ou trésorerie au crédit.
    Vente : client ou trésorerie au débit, vente HT et TVA facturée au crédit.
    """
    ttc = piece.montant_ttc or 0
    tva = piece.montant_tva or 0
    ht = piece.montant_ht if piece.montant_ht is not None else ttc - tva
    journal = piece.journal
    libelle = piece.libelle or f"{piece.get_type_piece_display()} {piece.tiers_nom}".strip()
    est_vente = journal is not None and journal.type_journal == "vente"

    if journal is not None and journal.compte_contrepartie:
        contrepartie = journal.compte_contrepartie
    elif piece.mode_paiement == "especes":
        contrepartie = COMPTE_CAISSE
    else:
        contrepartie = COMPTE_CLIENTS if est_vente else COMPTE_FOURNISSEURS

    lignes = []
    if est_vente:
        lignes.append({"compte": contrepartie, "libelle": libelle, "debit": ttc, "credit": 0})
        lignes.append({"compte": piece.compte or COMPTE_VENTES, "libelle": libelle, "debit": 0, "credit": ht})
        if tva:
            lignes.append({"compte": COMPTE_TVA_FACTUREE, "libelle": libelle, "debit": 0, "credit": tva})
    else:
        lignes.append({"compte": piece.compte or COMPTE_ACHAT_DEFAUT, "libelle": libelle, "debit": ht, "credit": 0})
        if tva:
            lignes.append({"compte": COMPTE_TVA_RECUPERABLE, "libelle": libelle, "debit": tva, "credit": 0})
        lignes.append({"compte": contrepartie, "libelle": libelle, "debit": 0, "credit": ttc})
    return lignes
