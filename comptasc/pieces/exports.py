"""Exports Excel : au format du classeur du comptable, ou une ligne par écriture."""

from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from . import syscohada

# Champs utilisables dans un modèle d'export, avec leur titre par défaut.
CHAMPS_EXPORT = {
    "date_piece": "Date",
    "journal": "Journal",
    "journal_code": "Code journal",
    "type_piece": "Type",
    "numero": "N° pièce",
    "tiers_nom": "Fournisseur / client",
    "tiers_identifiant": "Identifiant fiscal",
    "libelle": "Libellé",
    "compte": "Compte",
    "montant_ht": "Montant HT",
    "taux_tva": "Taux TVA (%)",
    "montant_tva": "TVA",
    "montant_ttc": "Montant TTC",
    "devise": "Devise",
    "mode_paiement": "Paiement",
    "statut": "Statut",
    "id": "Réf. ComptaSc",
}

COLONNES_PAR_DEFAUT = [
    {"champ": c, "titre": CHAMPS_EXPORT[c]}
    for c in ["date_piece", "journal_code", "numero", "tiers_nom", "libelle", "compte", "montant_ht", "montant_tva", "montant_ttc", "mode_paiement"]
]

CHAMPS_MONTANT = {"montant_ht", "montant_tva", "montant_ttc"}
ENTETE = Font(bold=True, color="FFFFFF")
FOND_ENTETE = PatternFill("solid", fgColor="1F4E79")
FORMAT_MONTANT = "#,##0"


def valeur(piece, champ, format_date):
    if champ == "journal":
        return piece.journal.nom if piece.journal else ""
    if champ == "journal_code":
        return piece.journal.code if piece.journal else ""
    if champ == "date_piece":
        return piece.date_piece.strftime(format_date) if piece.date_piece else ""
    if champ in {"type_piece", "mode_paiement", "statut"}:
        return getattr(piece, f"get_{champ}_display")()
    v = getattr(piece, champ, "")
    return float(v) if champ in CHAMPS_MONTANT | {"taux_tva"} and v is not None else ("" if v is None else v)


def _feuille(ws, titres):
    ws.append(titres)
    for cellule in ws[1]:
        cellule.font = ENTETE
        cellule.fill = FOND_ENTETE
        cellule.alignment = Alignment(horizontal="center")
    ws.freeze_panes = "A2"


def _ajuster_largeurs(ws):
    for i, colonne in enumerate(ws.columns, start=1):
        largeur = max(len(str(c.value or "")) for c in colonne)
        ws.column_dimensions[get_column_letter(i)].width = min(max(largeur + 2, 10), 50)


def export_classeur(pieces, modele=None):
    """Une ligne par pièce, avec les colonnes du modèle d'export."""
    colonnes = (modele.colonnes if modele else None) or COLONNES_PAR_DEFAUT
    format_date = modele.format_date if modele else "%d/%m/%Y"
    wb = Workbook()
    ws = wb.active
    ws.title = "Pièces"
    _feuille(ws, [c.get("titre") or CHAMPS_EXPORT.get(c["champ"], c["champ"]) for c in colonnes])
    for piece in pieces:
        ws.append([valeur(piece, c["champ"], format_date) for c in colonnes])
    for i, c in enumerate(colonnes, start=1):
        if c["champ"] in CHAMPS_MONTANT:
            for cellule in ws.iter_rows(min_row=2, min_col=i, max_col=i):
                cellule[0].number_format = FORMAT_MONTANT
    _ajuster_largeurs(ws)
    return _octets(wb)


def export_ecritures(pieces):
    """Une ligne par écriture (date, journal, compte, libellé, débit, crédit)."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Écritures"
    _feuille(ws, ["Date", "Journal", "N° pièce", "Compte", "Tiers", "Libellé", "Débit", "Crédit"])
    for piece in pieces:
        for ligne in syscohada.ecritures(piece):
            ws.append([
                piece.date_piece.strftime("%d/%m/%Y") if piece.date_piece else "",
                piece.journal.code if piece.journal else "",
                piece.numero,
                ligne["compte"],
                piece.tiers_nom,
                ligne["libelle"],
                float(ligne["debit"]) or None,
                float(ligne["credit"]) or None,
            ])
    for ligne in ws.iter_rows(min_row=2, min_col=7, max_col=8):
        for cellule in ligne:
            cellule.number_format = FORMAT_MONTANT
    _ajuster_largeurs(ws)
    return _octets(wb)


def _octets(wb):
    tampon = BytesIO()
    wb.save(tampon)
    return tampon.getvalue()
