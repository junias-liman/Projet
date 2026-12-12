from django import forms
from django.contrib.auth.forms import UserCreationForm

from .models import Entreprise, Journal, ModeleExport, Piece

EXTENSIONS_ACCEPTEES = (".pdf", ".jpg", ".jpeg", ".png", ".webp")
TAILLE_MAX = 10 * 1024 * 1024


class BootstrapMixin:
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for champ in self.fields.values():
            classe = "form-select" if isinstance(champ.widget, forms.Select) else "form-control"
            if isinstance(champ.widget, forms.CheckboxInput):
                classe = "form-check-input"
            champ.widget.attrs.setdefault("class", classe)


class EntrepriseForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Entreprise
        fields = ["nom", "pays", "devise", "identifiant_fiscal", "taux_tva_defaut"]


class InscriptionForm(BootstrapMixin, UserCreationForm):
    pass


class FichiersMultiples(forms.ClearableFileInput):
    allow_multiple_selected = True


class ChampFichiersMultiples(forms.FileField):
    def __init__(self, *args, **kwargs):
        kwargs.setdefault("widget", FichiersMultiples(attrs={"accept": "image/*,application/pdf"}))
        super().__init__(*args, **kwargs)

    def clean(self, data, initial=None):
        fichiers = data if isinstance(data, (list, tuple)) else [data]
        propres = [super(ChampFichiersMultiples, self).clean(f, initial) for f in fichiers if f]
        if not propres:
            raise forms.ValidationError("Choisissez au moins un fichier.")
        for f in propres:
            if not f.name.lower().endswith(EXTENSIONS_ACCEPTEES):
                raise forms.ValidationError(f"{f.name} : format non accepté (PDF, JPG, PNG, WEBP).")
            if f.size > TAILLE_MAX:
                raise forms.ValidationError(f"{f.name} dépasse 10 Mo.")
        return propres


class ImportForm(BootstrapMixin, forms.Form):
    fichiers = ChampFichiersMultiples(label="Pièces (photos ou PDF)")
    journal = forms.ModelChoiceField(
        queryset=Journal.objects.none(),
        required=False,
        empty_label="Classement automatique",
        label="Dossier de destination",
    )

    def __init__(self, *args, entreprise=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["journal"].queryset = Journal.objects.filter(entreprise=entreprise)


class PieceForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Piece
        fields = [
            "type_piece", "journal", "date_piece", "numero", "tiers_nom", "tiers_identifiant",
            "montant_ht", "taux_tva", "montant_tva", "montant_ttc", "devise", "mode_paiement",
            "compte", "libelle",
        ]
        widgets = {"date_piece": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["journal"].queryset = Journal.objects.filter(entreprise=self.instance.entreprise)
        douteux = self.instance.champs_douteux()
        for nom, champ in self.fields.items():
            if nom in douteux:
                champ.widget.attrs["class"] += " champ-douteux"


class JournalForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Journal
        fields = ["nom", "code", "type_journal", "compte_contrepartie"]

    def __init__(self, *args, entreprise=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.entreprise = entreprise

    def clean_code(self):
        code = self.cleaned_data["code"].upper()
        existe = Journal.objects.filter(entreprise=self.entreprise, code=code).exclude(pk=self.instance.pk)
        if existe.exists():
            raise forms.ValidationError("Ce code est déjà utilisé par un autre journal.")
        return code


class ExportForm(BootstrapMixin, forms.Form):
    FORMATS = [
        ("classeur", "Excel : classeur du comptable (une ligne par pièce)"),
        ("ecritures", "Excel : écritures (une ligne par écriture)"),
        ("sage", "Sage 100 : import paramétrable (.txt)"),
        ("fec", "Sage 100 : fichier FEC (.txt)"),
    ]
    STATUTS = [("validee", "Pièces validées"), ("validee_exportee", "Validées et déjà exportées"), ("toutes", "Toutes sauf rejetées")]

    format = forms.ChoiceField(choices=FORMATS)
    modele = forms.ModelChoiceField(queryset=ModeleExport.objects.none(), required=False, label="Modèle d'export")
    journal = forms.ModelChoiceField(queryset=Journal.objects.none(), required=False, empty_label="Tous les journaux")
    du = forms.DateField(required=False, label="Du", widget=forms.DateInput(attrs={"type": "date"}))
    au = forms.DateField(required=False, label="Au", widget=forms.DateInput(attrs={"type": "date"}))
    statuts = forms.ChoiceField(choices=STATUTS, label="Pièces")
    marquer_exportees = forms.BooleanField(required=False, initial=True, label="Marquer les pièces comme exportées")

    def __init__(self, *args, entreprise=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["modele"].queryset = ModeleExport.objects.filter(entreprise=entreprise)
        self.fields["journal"].queryset = Journal.objects.filter(entreprise=entreprise)
