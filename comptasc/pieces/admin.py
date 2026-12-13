from django.contrib import admin

from .models import Entreprise, Historique, Journal, Membre, ModeleExport, Piece, Tiers


class MembreInline(admin.TabularInline):
    model = Membre
    extra = 0


@admin.register(Entreprise)
class EntrepriseAdmin(admin.ModelAdmin):
    list_display = ("nom", "pays", "devise", "taux_tva_defaut")
    inlines = [MembreInline]


@admin.register(Journal)
class JournalAdmin(admin.ModelAdmin):
    list_display = ("nom", "code", "type_journal", "entreprise")
    list_filter = ("entreprise", "type_journal")


@admin.register(Tiers)
class TiersAdmin(admin.ModelAdmin):
    list_display = ("nom", "identifiant_fiscal", "compte_defaut", "entreprise")
    search_fields = ("nom",)


@admin.register(Piece)
class PieceAdmin(admin.ModelAdmin):
    list_display = ("id", "date_piece", "type_piece", "numero", "tiers_nom", "montant_ttc", "journal", "statut", "entreprise")
    list_filter = ("entreprise", "statut", "type_piece", "journal")
    search_fields = ("numero", "tiers_nom", "libelle")


admin.site.register(ModeleExport)


@admin.register(Historique)
class HistoriqueAdmin(admin.ModelAdmin):
    list_display = ("le", "utilisateur", "action", "piece", "entreprise")
    list_filter = ("entreprise", "action")
