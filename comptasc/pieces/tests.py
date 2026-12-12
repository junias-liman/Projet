import shutil
import tempfile
from datetime import date
from decimal import Decimal
from io import BytesIO
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from openpyxl import load_workbook

from . import exports, services, syscohada
from .demo import FACTURE_EXEMPLE, RECU_EXEMPLE, facture_pdf
from .extraction import analyser_texte, lire_date, lire_montant
from .models import Entreprise, Journal, Membre, Piece, Tiers

MEDIA = tempfile.mkdtemp()


class LectureTests(TestCase):
    def test_montants(self):
        self.assertEqual(lire_montant("1 250 000"), Decimal("1250000"))
        self.assertEqual(lire_montant("1.250.000"), Decimal("1250000"))
        self.assertEqual(lire_montant("12 500,50"), Decimal("12500.50"))
        self.assertEqual(lire_montant("12,500.00"), Decimal("12500.00"))
        self.assertEqual(lire_montant("118 000 FCFA"), Decimal("118000"))
        self.assertIsNone(lire_montant("abc"))

    def test_dates(self):
        self.assertEqual(lire_date("Date : 14/11/2026"), date(2026, 11, 14))
        self.assertEqual(lire_date("le 3 décembre 2026"), date(2026, 12, 3))
        self.assertEqual(lire_date("05-01-26"), date(2026, 1, 5))
        self.assertIsNone(lire_date("31/02/2026"))

    def test_facture(self):
        champs, confiance = analyser_texte("\n".join(FACTURE_EXEMPLE))
        self.assertEqual(champs["numero"], "FA-2026-0153")
        self.assertEqual(champs["montant_ht"], Decimal("100000"))
        self.assertEqual(champs["montant_tva"], Decimal("18000"))
        self.assertEqual(champs["montant_ttc"], Decimal("118000"))
        self.assertEqual(champs["taux_tva"], Decimal("18"))
        self.assertEqual(champs["devise"], "XOF")
        self.assertEqual(champs["mode_paiement"], "virement")
        self.assertTrue(champs["tiers_nom"].startswith("SODECI"))

    def test_recu(self):
        champs, _ = analyser_texte("\n".join(RECU_EXEMPLE))
        self.assertEqual(champs["type_piece"], "recu")
        self.assertEqual(champs["montant_ttc"], Decimal("25000"))
        self.assertEqual(champs["mode_paiement"], "especes")


class SyscohadaTests(TestCase):
    def test_compte_par_mot_cle(self):
        self.assertEqual(syscohada.proposer_compte("Consommation d'électricité CIE")[0], "6052")
        self.assertEqual(syscohada.proposer_compte("Carburant gasoil")[0], "6053")
        self.assertEqual(syscohada.proposer_compte("rien de connu")[0], "605")

    def test_compte_appris_du_tiers(self):
        tiers = Tiers(nom="Librairie de France", compte_defaut="6055")
        self.assertEqual(syscohada.proposer_compte("carburant", tiers)[0], "6055")

    def test_classement(self):
        self.assertEqual(syscohada.choisir_type_journal("recu", "especes"), "caisse")
        self.assertEqual(syscohada.choisir_type_journal("bordereau", ""), "bordereau")
        self.assertEqual(syscohada.choisir_type_journal("facture", "virement"), "achat")


@override_settings(MEDIA_ROOT=MEDIA, COMPTASC_EXTRACTION="texte")
class FluxCompletTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    def setUp(self):
        self.user = get_user_model().objects.create_user("compta", password="motdepasse-solide-1")
        self.entreprise = Entreprise.objects.create(nom="PME Test")
        Membre.objects.create(utilisateur=self.user, entreprise=self.entreprise, role=Membre.Role.ADMIN)
        services.initialiser_entreprise(self.entreprise)
        self.client.force_login(self.user)

    def importer(self, lignes, nom="facture.pdf", **donnees):
        fichier = SimpleUploadedFile(nom, facture_pdf(lignes), content_type="application/pdf")
        return self.client.post(reverse("importer"), {"fichiers": [fichier], **donnees})

    def test_journaux_par_defaut(self):
        codes = set(self.entreprise.journaux.values_list("code", flat=True))
        self.assertEqual(codes, {"AC", "VE", "CA", "BQ", "BO"})
        self.assertEqual(self.entreprise.devise, "XOF")

    def test_import_extraction_classement(self):
        reponse = self.importer(FACTURE_EXEMPLE)
        piece = Piece.objects.get()
        self.assertRedirects(reponse, reverse("verifier_piece", args=[piece.pk]))
        self.assertEqual(piece.statut, Piece.Statut.A_VERIFIER)
        self.assertEqual(piece.montant_ttc, Decimal("118000"))
        self.assertEqual(piece.journal.code, "AC")
        self.assertEqual(piece.compte, "6051")  # eau
        self.assertEqual(piece.alertes, [])

        self.importer(RECU_EXEMPLE, nom="recu.pdf")
        recu = Piece.objects.get(nom_fichier="recu.pdf")
        self.assertEqual(recu.journal.code, "CA")  # payé en espèces
        self.assertEqual(recu.compte, "6053")
        # Sans détail de TVA, le taux de l'entreprise est appliqué et signalé comme douteux.
        self.assertEqual(recu.montant_ht + recu.montant_tva, Decimal("25000"))
        self.assertIn("taux_tva", recu.champs_douteux())

    def test_journal_choisi_au_scan(self):
        bordereaux = Journal.objects.get(entreprise=self.entreprise, code="BO")
        self.importer(FACTURE_EXEMPLE, journal=bordereaux.pk)
        self.assertEqual(Piece.objects.get().journal, bordereaux)

    def test_doublon_detecte(self):
        self.importer(FACTURE_EXEMPLE)
        self.importer(FACTURE_EXEMPLE, nom="encore.pdf")
        doublon = Piece.objects.get(nom_fichier="encore.pdf")
        self.assertTrue(any("Doublon" in a for a in doublon.alertes))

    def test_verification_et_apprentissage(self):
        self.importer(FACTURE_EXEMPLE)
        piece = Piece.objects.get()
        url = reverse("verifier_piece", args=[piece.pk])
        self.assertContains(self.client.get(url), "FA-2026-0153")
        donnees = {
            "type_piece": "facture", "journal": piece.journal_id, "date_piece": "2026-11-14",
            "numero": "FA-2026-0153", "tiers_nom": "SODECI", "tiers_identifiant": "",
            "montant_ht": "100000", "taux_tva": "18", "montant_tva": "18000", "montant_ttc": "118000",
            "devise": "XOF", "mode_paiement": "virement", "compte": "6058", "libelle": "Eau octobre",
            "action": "valider",
        }
        self.assertRedirects(self.client.post(url, donnees), reverse("tableau_de_bord"))
        piece.refresh_from_db()
        self.assertEqual(piece.statut, Piece.Statut.VALIDEE)
        self.assertEqual(Tiers.objects.get(nom="SODECI").compte_defaut, "6058")

        # La pièce suivante du même fournisseur reprend le compte corrigé.
        lignes = ["SODECI", "FACTURE N° FA-2026-0201", "Date : 14/12/2026", "Total TTC : 59 000 FCFA"]
        self.importer(lignes, nom="sodeci2.pdf")
        self.assertEqual(Piece.objects.get(nom_fichier="sodeci2.pdf").compte, "6058")

    def test_controle_coherence(self):
        piece = Piece(entreprise=self.entreprise, montant_ht=Decimal("100"), montant_tva=Decimal("18"),
                      montant_ttc=Decimal("200"), taux_tva=Decimal("18"), date_piece=date.today())
        self.assertTrue(any("ne fait pas le TTC" in a for a in services.controler(piece)))

    def test_export_excel(self):
        self.importer(FACTURE_EXEMPLE)
        piece = Piece.objects.get()
        piece.statut = Piece.Statut.VALIDEE
        piece.save()
        reponse = self.client.post(reverse("exporter"), {"format": "ecritures", "statuts": "validee", "marquer_exportees": "on"})
        self.assertEqual(reponse.status_code, 200)
        ws = load_workbook(BytesIO(reponse.content)).active
        lignes = list(ws.iter_rows(min_row=2, values_only=True))
        self.assertEqual([l[3] for l in lignes], ["6051", "4452", "401"])
        self.assertEqual(sum(l[6] or 0 for l in lignes), sum(l[7] or 0 for l in lignes))  # équilibre
        piece.refresh_from_db()
        self.assertEqual(piece.statut, Piece.Statut.EXPORTEE)

        contenu = exports.export_classeur([piece], self.entreprise.modeles_export.first())
        ws = load_workbook(BytesIO(contenu)).active
        self.assertEqual(ws["A1"].value, "Date")
        self.assertEqual(ws["A2"].value, "14/11/2026")
        self.assertEqual(ws["I2"].value, 118000)

    def _piece_validee(self):
        self.importer(FACTURE_EXEMPLE)
        piece = Piece.objects.get()
        piece.statut = Piece.Statut.VALIDEE
        piece.save()
        return piece

    def test_export_sage(self):
        self._piece_validee()
        reponse = self.client.post(reverse("exporter"), {"format": "sage", "statuts": "validee"})
        self.assertEqual(reponse["Content-Disposition"].split("filename=")[1].strip('"')[-4:], ".txt")
        lignes = reponse.content.decode("cp1252").splitlines()
        self.assertEqual(lignes[0], "Journal;Date;Piece;CompteGeneral;CompteTiers;Libelle;Debit;Credit")
        self.assertEqual(lignes[1].split(";")[:4], ["AC", "141126", "FA-2026-0153", "6051"])
        fournisseur = lignes[3].split(";")
        self.assertEqual(fournisseur[3], "401")
        self.assertEqual(fournisseur[4], "SODECISOCIETEDEDI")  # 17 caractères au plus
        self.assertEqual(fournisseur[7], "118000,00")

    def test_export_fec(self):
        self._piece_validee()
        contenu = self.client.post(reverse("exporter"), {"format": "fec", "statuts": "validee"}).content.decode()
        lignes = [l.split("\t") for l in contenu.splitlines()]
        self.assertEqual(len(lignes[0]), 18)
        self.assertTrue(all(len(l) == 18 for l in lignes))
        self.assertEqual(lignes[1][3], "20261114")
        self.assertEqual(lignes[2][4], "4452")

    def test_valeurs_senegal(self):
        self.assertEqual(self.entreprise.pays, "Sénégal")
        self.assertEqual(self.entreprise.taux_tva_defaut, Decimal("18"))
        champs, _ = analyser_texte("SENELEC\nNINEA 005678912 2G3\nFacture n° 77\nTotal TTC 59 000 FCFA")
        self.assertEqual(champs["tiers_identifiant"], "NINEA 005678912 2G3")
        self.assertEqual(syscohada.proposer_compte("SENELEC facture")[0], "6052")
        self.assertEqual(syscohada.proposer_compte("Sonatel Orange")[0], "628")

    def test_application_installable(self):
        manifeste = self.client.get(reverse("manifeste")).json()
        self.assertEqual(manifeste["display"], "standalone")
        self.assertEqual(self.client.get("/sw.js")["Content-Type"], "application/javascript")
        self.assertEqual(self.client.get(reverse("hors_ligne")).status_code, 200)
        self.assertContains(self.client.get(reverse("importer")), "pieces/import.js")

    def test_ecritures_caisse(self):
        caisse = Journal.objects.get(entreprise=self.entreprise, code="CA")
        piece = Piece(entreprise=self.entreprise, journal=caisse, montant_ttc=Decimal("25000"), compte="6053")
        lignes = syscohada.ecritures(piece)
        self.assertEqual(lignes[-1]["compte"], "571")

    def test_separation_des_entreprises(self):
        autre = Entreprise.objects.create(nom="Autre PME")
        piece = Piece.objects.create(entreprise=autre, fichier=ContentFile(b"x", name="x.pdf"), nom_fichier="x.pdf")
        self.assertEqual(self.client.get(reverse("verifier_piece", args=[piece.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("fichier_piece", args=[piece.pk])).status_code, 404)

    def test_assistant_ne_valide_pas(self):
        assistant = get_user_model().objects.create_user("assistant", password="motdepasse-solide-2")
        Membre.objects.create(utilisateur=assistant, entreprise=self.entreprise, role=Membre.Role.ASSISTANT)
        self.client.force_login(assistant)
        self.assertEqual(self.client.get(reverse("importer")).status_code, 200)
        self.assertEqual(self.client.get(reverse("journal_modifier", args=[self.entreprise.journaux.first().pk])).status_code, 403)

    def test_moteur_claude_en_panne(self):
        en_panne = mock.Mock(side_effect=RuntimeError("pas de clé"))
        with mock.patch.dict("pieces.extraction.MOTEURS", {"claude": en_panne}):
            piece = services.importer_piece(
                self.entreprise, ContentFile(facture_pdf(FACTURE_EXEMPLE), name="f.pdf"), self.user, moteur="claude"
            )
        self.assertEqual(piece.moteur_extraction, "texte")
        self.assertEqual(piece.montant_ttc, Decimal("118000"))
        self.assertIn("Lecture automatique indisponible", piece.alertes[0])

    def test_inscription_et_entreprise(self):
        self.client.logout()
        reponse = self.client.post(reverse("inscription"), {
            "username": "nouveau", "password1": "Un-mot-de-passe-42", "password2": "Un-mot-de-passe-42",
        })
        self.assertRedirects(reponse, reverse("entreprise_nouvelle"))
        reponse = self.client.post(reverse("entreprise_nouvelle"), {
            "nom": "Boutique Awa", "pays": "Sénégal", "devise": "XOF", "identifiant_fiscal": "", "taux_tva_defaut": "18",
        })
        self.assertRedirects(reponse, reverse("tableau_de_bord"))
        self.assertEqual(Entreprise.objects.get(nom="Boutique Awa").journaux.count(), 5)


class MoteurClaudeTests(TestCase):
    def test_reponse_convertie(self):
        import json
        from types import SimpleNamespace

        from .extraction import CHAMPS, extraire_par_claude

        brut = dict.fromkeys(CHAMPS)
        brut.update({"type_piece": "facture", "date_piece": "2026-11-14", "montant_ttc": 118000, "taux_tva": 18,
                     "texte": "…", "confiance": dict.fromkeys(CHAMPS, 0.9)})
        reponse = SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=json.dumps(brut))])
        with tempfile.NamedTemporaryFile(suffix=".png") as f:
            f.write(b"\x89PNG fictif")
            f.flush()
            with mock.patch("anthropic.Anthropic") as client:
                client.return_value.beta.messages.create.return_value = reponse
                resultat = extraire_par_claude(f.name, "photo.png")
                appel = client.return_value.beta.messages.create.call_args.kwargs
        self.assertEqual(appel["messages"][0]["content"][0]["type"], "image")
        self.assertEqual(appel["output_config"]["format"]["type"], "json_schema")
        self.assertEqual(resultat["champs"]["date_piece"], date(2026, 11, 14))
        self.assertEqual(resultat["champs"]["montant_ttc"], Decimal("118000"))
        self.assertEqual(resultat["moteur"], "claude")
