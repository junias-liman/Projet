"""Traitement d'une pièce : extraction, contrôles, classement, validation."""

from datetime import date, timedelta
from decimal import Decimal

from django.db import transaction

from . import extraction, syscohada
from .models import JOURNAUX_PAR_DEFAUT, Historique, Journal, ModeleExport, Piece, Tiers

TAUX_TVA_CONNUS = {Decimal(t) for t in ("0", "5", "5.5", "9", "10", "15", "16", "18", "19.25", "20")}
TOLERANCE = Decimal("1")  # 1 franc d'écart toléré (arrondis)


def initialiser_entreprise(entreprise):
    """Crée les journaux standards et un modèle d'export si l'entreprise n'en a pas."""
    for nom, code, type_journal, contrepartie in JOURNAUX_PAR_DEFAUT:
        Journal.objects.get_or_create(
            entreprise=entreprise,
            code=code,
            defaults={"nom": nom, "type_journal": type_journal, "compte_contrepartie": contrepartie},
        )
    if not entreprise.modeles_export.exists():
        from .exports import COLONNES_PAR_DEFAUT

        ModeleExport.objects.create(entreprise=entreprise, nom="Classeur standard", colonnes=COLONNES_PAR_DEFAUT)


def completer_montants(piece):
    """Déduit le montant manquant quand deux des trois montants (ou le taux) sont connus."""
    ht, tva, ttc, taux = piece.montant_ht, piece.montant_tva, piece.montant_ttc, piece.taux_tva
    if ttc is None and ht is not None and tva is not None:
        piece.montant_ttc = ht + tva
    elif ht is None and ttc is not None and tva is not None:
        piece.montant_ht = ttc - tva
    elif tva is None and ht is not None and ttc is not None:
        piece.montant_tva = ttc - ht
    elif ttc is not None and ht is None and tva is None and taux is not None:
        piece.montant_ht = (ttc / (1 + taux / 100)).quantize(Decimal("1"))
        piece.montant_tva = ttc - piece.montant_ht
    if piece.taux_tva is None and piece.montant_ht and piece.montant_tva is not None:
        piece.taux_tva = (piece.montant_tva * 100 / piece.montant_ht).quantize(Decimal("0.01"))


def controler(piece):
    """Contrôles de cohérence. Renvoie la liste des alertes, en français."""
    alertes = []
    ht, tva, ttc = piece.montant_ht, piece.montant_tva, piece.montant_ttc
    if ht is not None and tva is not None and ttc is not None and abs(ht + tva - ttc) > TOLERANCE:
        alertes.append(f"HT + TVA ({ht + tva:,.0f}) ne fait pas le TTC ({ttc:,.0f}).".replace(",", " "))
    if ttc is None:
        alertes.append("Montant TTC manquant.")
    if piece.taux_tva is not None and piece.taux_tva.normalize() not in {t.normalize() for t in TAUX_TVA_CONNUS}:
        alertes.append(f"Taux de TVA inhabituel : {piece.taux_tva} %.")
    if piece.date_piece is None:
        alertes.append("Date manquante.")
    else:
        aujourd_hui = date.today()
        if piece.date_piece > aujourd_hui + timedelta(days=1):
            alertes.append("La date est dans le futur.")
        elif piece.date_piece < aujourd_hui - timedelta(days=365 * 10):
            alertes.append("La date a plus de 10 ans.")
    doublon = trouver_doublon(piece)
    if doublon is not None:
        alertes.append(f"Doublon possible de la pièce n° {doublon.pk} ({doublon}).")
    return alertes


def trouver_doublon(piece):
    autres = Piece.objects.filter(entreprise=piece.entreprise).exclude(pk=piece.pk).exclude(statut=Piece.Statut.REJETEE)
    if piece.empreinte:
        meme_fichier = autres.filter(empreinte=piece.empreinte).first()
        if meme_fichier:
            return meme_fichier
    if piece.numero and piece.montant_ttc is not None and piece.tiers_nom:
        return autres.filter(
            numero__iexact=piece.numero, montant_ttc=piece.montant_ttc, tiers_nom__iexact=piece.tiers_nom
        ).first()
    return None


def trouver_tiers(entreprise, nom):
    if not nom:
        return None
    return Tiers.objects.filter(entreprise=entreprise, nom__iexact=nom.strip()).first()


def classer(piece):
    """Classement automatique simple, si aucun journal n'a été choisi au scan."""
    if piece.journal_id:
        return
    type_journal = syscohada.choisir_type_journal(piece.type_piece, piece.mode_paiement)
    piece.journal = Journal.objects.filter(entreprise=piece.entreprise, type_journal=type_journal).first()


def appliquer_extraction(piece, resultat):
    champs = resultat["champs"]
    for champ, valeur in champs.items():
        if valeur in (None, ""):
            continue
        setattr(piece, champ, valeur)
    piece.confiance = {k: float(v) for k, v in (resultat.get("confiance") or {}).items() if v is not None}
    piece.texte_brut = resultat.get("texte", "")[:20000]
    piece.moteur_extraction = resultat.get("moteur", "")
    if not piece.devise:
        piece.devise = piece.entreprise.devise
    if piece.taux_tva is None and piece.montant_ttc is not None and piece.montant_ht is None and piece.montant_tva is None:
        # Pièce sans détail de TVA : on applique le taux de l'entreprise, à confirmer.
        piece.taux_tva = piece.entreprise.taux_tva_defaut
        piece.confiance["taux_tva"] = 0.3
    completer_montants(piece)


@transaction.atomic
def importer_piece(entreprise, fichier, utilisateur, journal=None, moteur=None):
    """Enregistre un fichier importé, lance l'extraction et prépare la vérification."""
    piece = Piece(entreprise=entreprise, journal=journal, fichier=fichier, nom_fichier=fichier.name, cree_par=utilisateur)
    piece.calculer_empreinte()
    piece.save()

    resultat = extraction.extraire(piece.fichier.path, piece.nom_fichier, moteur=moteur)
    appliquer_extraction(piece, resultat)

    piece.tiers = trouver_tiers(entreprise, piece.tiers_nom)
    classer(piece)
    type_journal = piece.journal.type_journal if piece.journal else None
    compte, _raison = syscohada.proposer_compte(piece.texte_brut, piece.tiers, type_journal)
    piece.compte = compte
    piece.confiance["compte"] = 0.9 if piece.tiers and piece.tiers.compte_defaut else 0.5
    piece.alertes = controler(piece)
    if resultat.get("erreur"):
        piece.alertes.insert(0, "Lecture automatique indisponible : vérifiez tous les champs.")
    piece.save()
    Historique.objects.create(
        entreprise=entreprise, piece=piece, utilisateur=utilisateur, action="import",
        details={"fichier": piece.nom_fichier, "moteur": piece.moteur_extraction},
    )
    return piece


@transaction.atomic
def enregistrer_correction(piece, utilisateur, champs_modifies, valider=False):
    """Enregistre la vérification du comptable, apprend le compte du tiers, valide si demandé."""
    completer_montants(piece)
    if piece.tiers_nom:
        tiers, _ = Tiers.objects.get_or_create(entreprise=piece.entreprise, nom=piece.tiers_nom.strip())
        if piece.tiers_identifiant and not tiers.identifiant_fiscal:
            tiers.identifiant_fiscal = piece.tiers_identifiant
        if piece.compte:
            # Apprentissage : la prochaine pièce de ce tiers reprendra ce compte.
            tiers.compte_defaut = piece.compte
        tiers.save()
        piece.tiers = tiers
    piece.alertes = controler(piece)
    if valider:
        piece.statut = Piece.Statut.VALIDEE
    piece.save()
    Historique.objects.create(
        entreprise=piece.entreprise, piece=piece, utilisateur=utilisateur,
        action="validation" if valider else "correction",
        details={"champs": sorted(champs_modifies)},
    )
    return piece


def piece_suivante(piece):
    return (
        Piece.objects.filter(entreprise=piece.entreprise, statut=Piece.Statut.A_VERIFIER)
        .exclude(pk=piece.pk)
        .order_by("cree_le")
        .first()
    )
