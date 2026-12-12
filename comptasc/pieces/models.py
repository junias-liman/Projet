"""Modèle de données de ComptaSc (MVP).

Entreprise -> Membre (rôle) -> Journal (dossier) -> Pièce, plus Tiers, Modèle
d'export et Historique des actions.
"""

import hashlib
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.urls import reverse


class Entreprise(models.Model):
    nom = models.CharField(max_length=200)
    pays = models.CharField(max_length=100, blank=True, default=settings.COMPTASC_PAYS_DEFAUT)
    devise = models.CharField(
        max_length=3,
        default=settings.COMPTASC_DEVISE_DEFAUT,
        help_text="Code ISO : XOF (UEMOA), XAF (CEMAC), etc.",
    )
    identifiant_fiscal = models.CharField(
        "NINEA / identifiant fiscal", max_length=50, blank=True, help_text="NINEA au Sénégal, NIF ou NCC ailleurs."
    )
    taux_tva_defaut = models.DecimalField(
        "taux de TVA par défaut (%)",
        max_digits=5,
        decimal_places=2,
        default=Decimal(settings.COMPTASC_TAUX_TVA_DEFAUT),
    )
    cree_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["nom"]

    def __str__(self):
        return self.nom


class Membre(models.Model):
    class Role(models.TextChoices):
        ADMIN = "admin", "Administrateur"
        COMPTABLE = "comptable", "Comptable"
        ASSISTANT = "assistant", "Assistant (scan seul)"
        LECTEUR = "lecteur", "Lecteur"

    utilisateur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="adhesions")
    entreprise = models.ForeignKey(Entreprise, on_delete=models.CASCADE, related_name="membres")
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.COMPTABLE)

    class Meta:
        unique_together = [("utilisateur", "entreprise")]

    def __str__(self):
        return f"{self.utilisateur} – {self.entreprise} ({self.get_role_display()})"

    @property
    def peut_scanner(self):
        return self.role != self.Role.LECTEUR

    @property
    def peut_valider(self):
        return self.role in {self.Role.ADMIN, self.Role.COMPTABLE}


class Journal(models.Model):
    """Un dossier de classement, par exemple « Journal achat »."""

    class Type(models.TextChoices):
        ACHAT = "achat", "Achats"
        VENTE = "vente", "Ventes"
        CAISSE = "caisse", "Caisse"
        BANQUE = "banque", "Banque"
        BORDEREAU = "bordereau", "Bordereaux"
        AUTRE = "autre", "Autre"

    entreprise = models.ForeignKey(Entreprise, on_delete=models.CASCADE, related_name="journaux")
    nom = models.CharField(max_length=100)
    code = models.CharField(max_length=10, help_text="Code court du journal, par exemple AC, CA, BQ.")
    type_journal = models.CharField("type", max_length=20, choices=Type.choices, default=Type.AUTRE)
    compte_contrepartie = models.CharField(
        "compte de contrepartie",
        max_length=20,
        blank=True,
        help_text="Compte de trésorerie du journal (571 caisse, 521 banque). Vide = compte du tiers.",
    )

    class Meta:
        ordering = ["nom"]
        unique_together = [("entreprise", "code")]
        verbose_name_plural = "journaux"

    def __str__(self):
        return self.nom


# Journaux créés automatiquement pour toute nouvelle entreprise.
JOURNAUX_PAR_DEFAUT = [
    ("Journal achat", "AC", Journal.Type.ACHAT, ""),
    ("Journal ventes", "VE", Journal.Type.VENTE, ""),
    ("Journal caisse", "CA", Journal.Type.CAISSE, "571"),
    ("Journal banque", "BQ", Journal.Type.BANQUE, "521"),
    ("Journal bordereaux", "BO", Journal.Type.BORDEREAU, ""),
]


class Tiers(models.Model):
    """Fournisseur ou client. Retient le compte choisi par le comptable."""

    entreprise = models.ForeignKey(Entreprise, on_delete=models.CASCADE, related_name="tiers")
    nom = models.CharField(max_length=200)
    identifiant_fiscal = models.CharField(max_length=50, blank=True)
    compte_defaut = models.CharField("compte SYSCOHADA par défaut", max_length=20, blank=True)
    code_auxiliaire = models.CharField(
        "code tiers (Sage)", max_length=17, blank=True,
        help_text="Numéro de compte tiers dans Sage. Vide = calculé à partir du nom.",
    )

    class Meta:
        ordering = ["nom"]
        unique_together = [("entreprise", "nom")]
        verbose_name_plural = "tiers"

    def __str__(self):
        return self.nom


def chemin_piece(instance, filename):
    """Range les fichiers par entreprise, pour séparer les données de chaque client."""
    return f"pieces/{instance.entreprise_id}/{filename}"


class Piece(models.Model):
    class Type(models.TextChoices):
        FACTURE = "facture", "Facture"
        RECU = "recu", "Reçu"
        BORDEREAU = "bordereau", "Bordereau"
        FICHE_CAISSE = "fiche_caisse", "Fiche de caisse"
        AUTRE = "autre", "Autre"

    class Statut(models.TextChoices):
        A_VERIFIER = "a_verifier", "À vérifier"
        VALIDEE = "validee", "Validée"
        EXPORTEE = "exportee", "Exportée"
        REJETEE = "rejetee", "Rejetée"

    class Paiement(models.TextChoices):
        INCONNU = "", "Non précisé"
        ESPECES = "especes", "Espèces"
        CHEQUE = "cheque", "Chèque"
        VIREMENT = "virement", "Virement"
        MOBILE_MONEY = "mobile_money", "Mobile Money"
        CARTE = "carte", "Carte bancaire"

    entreprise = models.ForeignKey(Entreprise, on_delete=models.CASCADE, related_name="pieces")
    journal = models.ForeignKey(Journal, on_delete=models.SET_NULL, null=True, blank=True, related_name="pieces")
    fichier = models.FileField(upload_to=chemin_piece)
    nom_fichier = models.CharField(max_length=255, blank=True)
    empreinte = models.CharField(max_length=64, blank=True, db_index=True, editable=False)

    type_piece = models.CharField("type de pièce", max_length=20, choices=Type.choices, default=Type.FACTURE)
    statut = models.CharField(max_length=20, choices=Statut.choices, default=Statut.A_VERIFIER, db_index=True)

    date_piece = models.DateField("date", null=True, blank=True)
    numero = models.CharField("numéro de pièce", max_length=100, blank=True)
    tiers = models.ForeignKey(Tiers, on_delete=models.SET_NULL, null=True, blank=True, related_name="pieces")
    tiers_nom = models.CharField("fournisseur ou client", max_length=200, blank=True)
    tiers_identifiant = models.CharField("NINEA / identifiant fiscal du tiers", max_length=50, blank=True)
    montant_ht = models.DecimalField("montant HT", max_digits=15, decimal_places=2, null=True, blank=True)
    montant_tva = models.DecimalField("TVA", max_digits=15, decimal_places=2, null=True, blank=True)
    montant_ttc = models.DecimalField("montant TTC", max_digits=15, decimal_places=2, null=True, blank=True)
    taux_tva = models.DecimalField("taux de TVA (%)", max_digits=5, decimal_places=2, null=True, blank=True)
    devise = models.CharField(max_length=3, blank=True)
    mode_paiement = models.CharField(
        "mode de paiement", max_length=20, choices=Paiement.choices, default=Paiement.INCONNU, blank=True
    )
    compte = models.CharField("compte SYSCOHADA", max_length=20, blank=True)
    libelle = models.CharField("libellé", max_length=255, blank=True)

    confiance = models.JSONField(default=dict, blank=True, help_text="Indice de confiance (0 à 1) par champ.")
    alertes = models.JSONField(default=list, blank=True)
    texte_brut = models.TextField(blank=True)
    moteur_extraction = models.CharField(max_length=30, blank=True)

    cree_par = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    cree_le = models.DateTimeField(auto_now_add=True)
    modifie_le = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-cree_le"]
        verbose_name = "pièce"

    def __str__(self):
        return f"{self.get_type_piece_display()} {self.numero or self.nom_fichier}".strip()

    def get_absolute_url(self):
        return reverse("verifier_piece", args=[self.pk])

    @property
    def est_image(self):
        return self.nom_fichier.lower().endswith((".jpg", ".jpeg", ".png", ".webp", ".gif"))

    @property
    def est_pdf(self):
        return self.nom_fichier.lower().endswith(".pdf")

    def champs_douteux(self, seuil=0.7):
        return {champ for champ, score in (self.confiance or {}).items() if score is not None and score < seuil}

    def calculer_empreinte(self):
        h = hashlib.sha256()
        self.fichier.open("rb")
        for bloc in self.fichier.chunks():
            h.update(bloc)
        self.fichier.seek(0)
        self.empreinte = h.hexdigest()
        return self.empreinte


class ModeleExport(models.Model):
    """Colonnes du classeur Excel du comptable, dans son ordre."""

    entreprise = models.ForeignKey(Entreprise, on_delete=models.CASCADE, related_name="modeles_export")
    nom = models.CharField(max_length=100)
    colonnes = models.JSONField(
        default=list,
        help_text='Liste de {"champ": "date_piece", "titre": "Date"}. Champs possibles : voir exports.CHAMPS_EXPORT.',
    )
    format_date = models.CharField(max_length=20, default="%d/%m/%Y")

    class Meta:
        ordering = ["nom"]
        verbose_name = "modèle d'export"
        verbose_name_plural = "modèles d'export"

    def __str__(self):
        return self.nom


class Historique(models.Model):
    """Journal des actions : qui a importé, modifié, validé ou exporté quoi."""

    entreprise = models.ForeignKey(Entreprise, on_delete=models.CASCADE, related_name="historique")
    piece = models.ForeignKey(Piece, on_delete=models.SET_NULL, null=True, blank=True, related_name="historique")
    utilisateur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    action = models.CharField(max_length=30)
    details = models.JSONField(default=dict, blank=True)
    le = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-le"]
        verbose_name = "action"
        verbose_name_plural = "historique"

    def __str__(self):
        return f"{self.le:%d/%m/%Y %H:%M} {self.utilisateur} {self.action}"
