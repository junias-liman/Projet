from datetime import date

from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q, Sum
from django.contrib.staticfiles import finders
from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from django.templatetags.static import static
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.decorators.http import require_POST

from . import exports, services
from .acces import CLE_SESSION, avec_entreprise
from .forms import EntrepriseForm, ExportForm, ImportForm, InscriptionForm, JournalForm, PieceForm
from .models import Historique, Journal, Membre, Piece


def inscription(request):
    if request.user.is_authenticated:
        return redirect("tableau_de_bord")
    form = InscriptionForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        utilisateur = form.save()
        login(request, utilisateur)
        messages.success(request, "Compte créé. Indiquez maintenant votre entreprise.")
        return redirect("entreprise_nouvelle")
    return render(request, "registration/inscription.html", {"form": form})


@login_required
def entreprise_nouvelle(request):
    form = EntrepriseForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        entreprise = form.save()
        Membre.objects.create(utilisateur=request.user, entreprise=entreprise, role=Membre.Role.ADMIN)
        services.initialiser_entreprise(entreprise)
        request.session[CLE_SESSION] = entreprise.pk
        messages.success(request, f"{entreprise} est prête : ses journaux standards ont été créés.")
        return redirect("tableau_de_bord")
    return render(request, "pieces/entreprise_form.html", {"form": form})


@login_required
@require_POST
def choisir_entreprise(request):
    membre = Membre.objects.filter(utilisateur=request.user, entreprise_id=request.POST.get("entreprise")).first()
    if membre:
        request.session[CLE_SESSION] = membre.entreprise_id
    return redirect("tableau_de_bord")


@avec_entreprise()
def tableau_de_bord(request):
    pieces = Piece.objects.filter(entreprise=request.entreprise).select_related("journal")
    q = request.GET.get("q", "").strip()
    statut = request.GET.get("statut", "")
    journal_id = request.GET.get("journal", "")
    if q:
        filtre = Q(tiers_nom__icontains=q) | Q(numero__icontains=q) | Q(libelle__icontains=q) | Q(texte_brut__icontains=q)
        try:
            filtre |= Q(montant_ttc=int(q.replace(" ", "")))
        except ValueError:
            pass
        pieces = pieces.filter(filtre)
    if statut:
        pieces = pieces.filter(statut=statut)
    if journal_id:
        pieces = pieces.filter(journal_id=journal_id)
    compteurs = dict(
        Piece.objects.filter(entreprise=request.entreprise).values_list("statut").annotate(n=Count("id"))
    )
    return render(request, "pieces/tableau_de_bord.html", {
        "pieces": pieces[:200],
        "compteurs": [(s, libelle, compteurs.get(s, 0)) for s, libelle in Piece.Statut.choices],
        "journaux": request.entreprise.journaux.all(),
        "statuts": Piece.Statut.choices,
        "filtres": {"q": q, "statut": statut, "journal": journal_id},
        "prochaine": Piece.objects.filter(entreprise=request.entreprise, statut=Piece.Statut.A_VERIFIER).order_by("cree_le").first(),
    })


@avec_entreprise("scanner")
def importer(request):
    form = ImportForm(request.POST or None, request.FILES or None, entreprise=request.entreprise)
    if request.method == "POST" and form.is_valid():
        importees = [
            services.importer_piece(request.entreprise, f, request.user, journal=form.cleaned_data["journal"])
            for f in form.cleaned_data["fichiers"]
        ]
        messages.success(request, f"{len(importees)} pièce(s) importée(s). Vérifiez les champs lus.")
        if request.membre.peut_valider:
            return redirect("verifier_piece", importees[0].pk)
        return redirect("importer")
    return render(request, "pieces/importer.html", {"form": form})


def _piece(request, pk):
    return get_object_or_404(Piece.objects.select_related("journal", "entreprise"), pk=pk, entreprise=request.entreprise)


@xframe_options_sameorigin
@avec_entreprise()
def fichier_piece(request, pk):
    """Sert l'original de la pièce, seulement aux membres de son entreprise."""
    piece = _piece(request, pk)
    try:
        return FileResponse(piece.fichier.open("rb"), filename=piece.nom_fichier)
    except FileNotFoundError:
        raise Http404("Fichier introuvable")


@avec_entreprise()
def verifier_piece(request, pk):
    piece = _piece(request, pk)
    peut_modifier = request.membre.peut_valider and piece.statut != Piece.Statut.EXPORTEE
    form = PieceForm(request.POST or None, instance=piece)
    if request.method == "POST":
        if not peut_modifier:
            messages.error(request, "Cette pièce ne peut pas être modifiée.")
            return redirect("verifier_piece", pk)
        action = request.POST.get("action", "enregistrer")
        if action == "rejeter":
            piece.statut = Piece.Statut.REJETEE
            piece.save(update_fields=["statut", "modifie_le"])
            Historique.objects.create(entreprise=piece.entreprise, piece=piece, utilisateur=request.user, action="rejet")
            messages.info(request, "Pièce rejetée.")
            return _vers_suivante(piece)
        if form.is_valid():
            piece = form.save(commit=False)
            services.enregistrer_correction(piece, request.user, form.changed_data, valider=action == "valider")
            if action == "valider":
                messages.success(request, "Pièce validée.")
                return _vers_suivante(piece)
            messages.success(request, "Modifications enregistrées.")
            return redirect("verifier_piece", pk)
    return render(request, "pieces/verifier.html", {
        "piece": piece,
        "form": form,
        "peut_modifier": peut_modifier,
        "historique": piece.historique.select_related("utilisateur")[:10],
        "restantes": Piece.objects.filter(entreprise=piece.entreprise, statut=Piece.Statut.A_VERIFIER).count(),
    })


def _vers_suivante(piece):
    suivante = services.piece_suivante(piece)
    return redirect("verifier_piece", suivante.pk) if suivante else redirect("tableau_de_bord")


@avec_entreprise()
def journaux(request):
    form = JournalForm(request.POST or None, entreprise=request.entreprise)
    if request.method == "POST":
        if not request.membre.peut_valider:
            messages.error(request, "Votre rôle ne permet pas de créer un journal.")
        elif form.is_valid():
            journal = form.save(commit=False)
            journal.entreprise = request.entreprise
            journal.save()
            messages.success(request, f"Journal « {journal} » créé.")
            return redirect("journaux")
    liste = request.entreprise.journaux.annotate(
        nb=Count("pieces", filter=~Q(pieces__statut=Piece.Statut.REJETEE)),
        total=Sum("pieces__montant_ttc", filter=~Q(pieces__statut=Piece.Statut.REJETEE)),
    )
    return render(request, "pieces/journaux.html", {"journaux": liste, "form": form})


@avec_entreprise("valider")
def journal_modifier(request, pk):
    journal = get_object_or_404(Journal, pk=pk, entreprise=request.entreprise)
    form = JournalForm(request.POST or None, instance=journal, entreprise=request.entreprise)
    if request.method == "POST":
        if request.POST.get("action") == "supprimer":
            if journal.pieces.exists():
                messages.error(request, "Ce journal contient des pièces : déplacez-les avant de le supprimer.")
            else:
                journal.delete()
                messages.info(request, "Journal supprimé.")
                return redirect("journaux")
        elif form.is_valid():
            form.save()
            messages.success(request, "Journal modifié.")
            return redirect("journaux")
    return render(request, "pieces/journal_form.html", {"form": form, "journal": journal})


@avec_entreprise()
def exporter(request):
    form = ExportForm(request.POST or None, entreprise=request.entreprise)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        pieces = Piece.objects.filter(entreprise=request.entreprise).select_related("journal")
        if d["statuts"] == "validee":
            pieces = pieces.filter(statut=Piece.Statut.VALIDEE)
        elif d["statuts"] == "validee_exportee":
            pieces = pieces.filter(statut__in=[Piece.Statut.VALIDEE, Piece.Statut.EXPORTEE])
        else:
            pieces = pieces.exclude(statut=Piece.Statut.REJETEE)
        if d["journal"]:
            pieces = pieces.filter(journal=d["journal"])
        if d["du"]:
            pieces = pieces.filter(date_piece__gte=d["du"])
        if d["au"]:
            pieces = pieces.filter(date_piece__lte=d["au"])
        pieces = list(pieces.order_by("date_piece", "pk"))
        if not pieces:
            messages.warning(request, "Aucune pièce ne correspond à ces critères.")
            return render(request, "pieces/exporter.html", {"form": form})

        type_xlsx = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        if d["format"] == "ecritures":
            contenu, extension, type_mime = exports.export_ecritures(pieces), "xlsx", type_xlsx
        elif d["format"] == "sage":
            contenu, extension, type_mime = exports.export_sage(pieces), "txt", "text/plain; charset=windows-1252"
        elif d["format"] == "fec":
            contenu, extension, type_mime = exports.export_fec(pieces), "txt", "text/plain; charset=utf-8"
        else:
            contenu, extension, type_mime = exports.export_classeur(pieces, d["modele"]), "xlsx", type_xlsx
        if d["marquer_exportees"] and request.membre.peut_valider:
            Piece.objects.filter(pk__in=[p.pk for p in pieces], statut=Piece.Statut.VALIDEE).update(statut=Piece.Statut.EXPORTEE)
        Historique.objects.create(
            entreprise=request.entreprise, utilisateur=request.user, action="export",
            details={"format": d["format"], "pieces": [p.pk for p in pieces]},
        )
        nom = f"comptasc_{d['format']}_{date.today():%Y%m%d}.{extension}"
        reponse = HttpResponse(contenu, content_type=type_mime)
        reponse["Content-Disposition"] = f'attachment; filename="{nom}"'
        return reponse
    return render(request, "pieces/exporter.html", {"form": form})


# --- Application installable (PWA) ----------------------------------------------

def manifeste(request):
    return JsonResponse({
        "name": "ComptaSc",
        "short_name": "ComptaSc",
        "description": "Scanner, vérifier, classer et exporter vos pièces comptables.",
        "lang": "fr",
        "start_url": "/",
        "scope": "/",
        "display": "standalone",
        "background_color": "#f8f9fa",
        "theme_color": "#0d6efd",
        "icons": [
            {"src": static("pieces/icones/comptasc-192.png"), "sizes": "192x192", "type": "image/png"},
            {"src": static("pieces/icones/comptasc-512.png"), "sizes": "512x512", "type": "image/png", "purpose": "any maskable"},
        ],
        "shortcuts": [{"name": "Scanner une pièce", "url": "/importer/"}],
    }, content_type="application/manifest+json", json_dumps_params={"ensure_ascii": False})


def service_worker(request):
    """Servi à la racine pour que le service worker couvre tout le site."""
    with open(finders.find("pieces/sw.js"), "rb") as f:
        reponse = HttpResponse(f.read(), content_type="application/javascript")
    reponse["Cache-Control"] = "no-cache"
    return reponse


def hors_ligne(request):
    return render(request, "pieces/hors_ligne.html")
