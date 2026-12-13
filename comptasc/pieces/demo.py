"""Génère des factures fictives au format PDF (pour les tests et la démonstration)."""

from io import BytesIO


def facture_pdf(lignes):
    """Renvoie les octets d'un PDF d'une page contenant `lignes` (texte réel, lisible par pypdf)."""
    from reportlab.lib.pagesizes import A5
    from reportlab.pdfgen import canvas

    tampon = BytesIO()
    c = canvas.Canvas(tampon, pagesize=A5)
    y = 560
    for ligne in lignes:
        c.drawString(40, y, ligne)
        y -= 20
    c.save()
    return tampon.getvalue()


FACTURE_EXEMPLE = [
    "SODECI - Societe de Distribution d'Eau",
    "NCC 9001234 A",
    "FACTURE N° FA-2026-0153",
    "Date : 14/11/2026",
    "Consommation d'eau octobre 2026",
    "Total HT : 100 000 FCFA",
    "TVA 18 % : 18 000",
    "Total TTC : 118 000 FCFA",
    "Reglement par virement",
]

RECU_EXEMPLE = [
    "Station Oryx Plateau",
    "RECU N° 4471",
    "Date : 02/12/2026",
    "Carburant gasoil",
    "Net a payer : 25 000 FCFA",
    "Paye en especes",
]
