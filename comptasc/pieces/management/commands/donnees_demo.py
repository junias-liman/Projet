from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand

from pieces import services
from pieces.demo import FACTURE_EXEMPLE, RECU_EXEMPLE, facture_pdf
from pieces.models import Entreprise, Membre


class Command(BaseCommand):
    help = "Crée un utilisateur « demo » (mot de passe « demo-comptasc ») et deux pièces d'exemple."

    def handle(self, *args, **options):
        User = get_user_model()
        user, cree = User.objects.get_or_create(username="demo")
        if cree:
            user.set_password("demo-comptasc")
            user.save()
        entreprise, _ = Entreprise.objects.get_or_create(nom="PME Démo", defaults={"pays": "Côte d'Ivoire"})
        Membre.objects.get_or_create(utilisateur=user, entreprise=entreprise, defaults={"role": Membre.Role.ADMIN})
        services.initialiser_entreprise(entreprise)
        if not entreprise.pieces.exists():
            for nom, lignes in (("facture_sodeci.pdf", FACTURE_EXEMPLE), ("recu_carburant.pdf", RECU_EXEMPLE)):
                services.importer_piece(entreprise, ContentFile(facture_pdf(lignes), name=nom), user, moteur="texte")
        self.stdout.write(self.style.SUCCESS("Connectez-vous avec demo / demo-comptasc"))
