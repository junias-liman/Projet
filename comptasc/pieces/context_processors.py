def entreprise_courante(request):
    membre = getattr(request, "membre", None)
    if membre is None and getattr(request, "user", None) and request.user.is_authenticated:
        from .acces import membre_courant

        membre = membre_courant(request)
    if membre is None:
        return {}
    return {
        "membre": membre,
        "entreprise": membre.entreprise,
        "mes_adhesions": request.user.adhesions.select_related("entreprise"),
    }
