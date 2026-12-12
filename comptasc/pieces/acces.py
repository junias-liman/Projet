"""Accès par entreprise : chaque utilisateur ne voit que les entreprises dont il est membre."""

from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect

from .models import Membre

CLE_SESSION = "entreprise_id"


def membre_courant(request):
    adhesions = Membre.objects.filter(utilisateur=request.user).select_related("entreprise")
    entreprise_id = request.session.get(CLE_SESSION)
    membre = adhesions.filter(entreprise_id=entreprise_id).first() if entreprise_id else None
    if membre is None:
        membre = adhesions.order_by("entreprise__nom").first()
        if membre is not None:
            request.session[CLE_SESSION] = membre.entreprise_id
    return membre


def avec_entreprise(droit=None):
    """Décorateur : exige une connexion et une entreprise ; `droit` = "scanner" ou "valider"."""

    def decorateur(vue):
        @login_required
        @wraps(vue)
        def enveloppe(request, *args, **kwargs):
            membre = membre_courant(request)
            if membre is None:
                return redirect("entreprise_nouvelle")
            if droit and not getattr(membre, f"peut_{droit}"):
                raise PermissionDenied("Votre rôle ne permet pas cette action.")
            request.membre = membre
            request.entreprise = membre.entreprise
            return vue(request, *args, **kwargs)

        return enveloppe

    return decorateur
