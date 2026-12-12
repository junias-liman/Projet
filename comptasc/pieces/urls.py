from django.urls import path

from . import views

urlpatterns = [
    path("", views.tableau_de_bord, name="tableau_de_bord"),
    path("inscription/", views.inscription, name="inscription"),
    path("entreprise/nouvelle/", views.entreprise_nouvelle, name="entreprise_nouvelle"),
    path("entreprise/choisir/", views.choisir_entreprise, name="choisir_entreprise"),
    path("importer/", views.importer, name="importer"),
    path("pieces/<int:pk>/", views.verifier_piece, name="verifier_piece"),
    path("pieces/<int:pk>/fichier/", views.fichier_piece, name="fichier_piece"),
    path("journaux/", views.journaux, name="journaux"),
    path("journaux/<int:pk>/", views.journal_modifier, name="journal_modifier"),
    path("exporter/", views.exporter, name="exporter"),
    path("manifest.webmanifest", views.manifeste, name="manifeste"),
    path("sw.js", views.service_worker, name="service_worker"),
    path("hors-ligne/", views.hors_ligne, name="hors_ligne"),
]
