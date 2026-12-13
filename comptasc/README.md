# ComptaSc — première version (MVP)

ComptaSc remplace la saisie manuelle des pièces papier : on photographie ou on importe une facture, l'application lit ses champs, le comptable les vérifie, la pièce est classée dans un journal, puis tout part en Excel.

Cahier des charges : https://claude.ai/artifact/3CRTibwzYB3o9Q59gEyhUo

## Ce que fait cette version

| Étape | Ce qui marche |
| --- | --- |
| Capture | Import de PDF, JPG, PNG, WEBP (plusieurs à la fois). Sur téléphone, l'appareil photo ou la galerie ; les photos sont réduites avant l'envoi (une photo de 16 Mo part en moins de 1 Mo). Choix du journal au moment du scan, ou classement automatique. |
| Téléphone | Application installable sur Android (« Ajouter à l'écran d'accueil ») : icône, plein écran, interface gardée en cache, page « pas de connexion » au lieu d'une erreur. |
| Extraction | Type, date, numéro, fournisseur, identifiant fiscal (NIF, NCC, NINEA…), HT, TVA, TTC, taux, devise, mode de paiement. Indice de confiance par champ. Montant manquant recalculé (HT + TVA = TTC). |
| Contrôles | HT + TVA = TTC, date plausible, taux de TVA connu, doublons (même fichier, ou même fournisseur + numéro + montant). |
| Vérification | Écran côte à côte : la pièce à gauche, les champs à droite, champs douteux en jaune. « Valider et passer à la suivante », « Rejeter ». Statuts : à vérifier, validée, exportée, rejetée. |
| Apprentissage | Le compte choisi pour un fournisseur est repris automatiquement pour ses pièces suivantes. |
| Journaux | Journal achat (AC), ventes (VE), caisse (CA, 571), banque (BQ, 521), bordereaux (BO) créés d'office ; le comptable en crée, renomme ou supprime d'autres. |
| Compte SYSCOHADA | Proposé par mots-clés (eau 6051, électricité 6052, carburant 6053, fournitures de bureau 6055, loyer 622, télécoms 628…), sinon 605. |
| Export Sage 100 | Fichier texte pour l'import paramétrable de Sage 100, ou fichier FEC (18 colonnes). Compte tiers rempli sur les lignes 401 / 411. Voir « Importer dans Sage » ci-dessous. |
| Export Excel | « Classeur » : une ligne par pièce, colonnes réglables dans l'administration (modèle d'export). « Écritures » : une ligne par écriture (charge au débit, TVA récupérable 4452, fournisseur 401 ou trésorerie au crédit). Filtre par journal, période, statut. |
| Comptes | Inscription, plusieurs entreprises par compte, rôles administrateur, comptable, assistant (scan seul), lecteur. Chaque entreprise ne voit que ses pièces. Historique des actions. |

## Choix faits pour avancer (à relire)

Liman a laissé ces points ouverts ; voici ce qui a été retenu, tout est modifiable.

Réponses de Liman du 12/12/2026 : cible les deux (PME et cabinets), **Sénégal** en premier, mobile **et** web dès la V1, logiciel en aval **Sage**, prix à discuter, première version testable pour le 13/12.

1. **Devise : XOF** (franc CFA UEMOA), confirmée par Liman. XAF et autres devises restent possibles par entreprise.
2. **Pays : Sénégal par défaut.** TVA **18 %**, identifiant fiscal **NINEA** (lu sur les pièces), fuseau horaire `Africa/Dakar`, fournisseurs locaux reconnus pour le compte proposé (Senelec, Sen'Eau / SDE, Sonatel / Orange, Free, Expresso, stations-service…). Tout reste réglable par entreprise.
3. **Cible : PME et cabinets.** Un cabinet gère plusieurs clients en créant une entreprise par client et passe de l'une à l'autre dans la barre du haut.
4. **Mobile et web avec un seul code** : application web installable (PWA). Pas encore d'application Android du Play Store, ni de file d'attente des photos hors ligne.
5. **Moteur d'extraction : deux moteurs interchangeables.**
   - `texte` (par défaut) : lit le texte des PDF numériques, gratuit et hors ligne. Il ne lit pas les photos ; le comptable saisit alors les champs à l'écran de vérification.
   - `claude` : envoie la pièce à l'API Claude (modèle `claude-opus-5-5`), qui lit photos, manuscrit et tampons. Il faut une clé `ANTHROPIC_API_KEY` et cela coûte quelques francs par pièce. En cas d'erreur, l'application retombe sur le moteur `texte`.
6. **Base de données : SQLite** pour développer, **PostgreSQL** dès que `POSTGRES_DB` est défini (comme le prévoit le cahier des charges).
7. **Extraction synchrone** : la lecture se fait pendant l'import. Une file de tâches (Celery + Redis) viendra quand les volumes l'exigeront.
8. **Bootstrap est livré avec l'application** (pas de CDN), pour que l'interface s'affiche même avec une connexion faible.
9. **Comptes SYSCOHADA proposés : à faire relire par un comptable** avant la mise en production (fichier `pieces/syscohada.py`).
10. **Dossier séparé** : tout ComptaSc vit dans `comptasc/` ; l'ancien projet de pressing (branche `master`) n'est pas touché.

## Pas encore fait (prochaines étapes)

- File d'attente hors ligne des photos (scan sans réseau, envoi au retour de la connexion).
- Recadrage automatique des photos.
- Vérifier l'import Sage sur la version de Sage utilisée par Liman (100, i7, 100c…).
- Export PDF des pièces avec récapitulatif.
- Mesurer la précision de l'extraction sur 30 à 50 vraies pièces anonymisées.
- Importer le vrai classeur Excel d'un comptable comme modèle d'export.
- Génération de factures (V2).

## Importer dans Sage 100

Deux fichiers au choix, dans « Exporter » :

- **Sage 100 : import paramétrable (.txt)**, séparateur point-virgule, encodage Windows : `Journal;Date;Piece;CompteGeneral;CompteTiers;Libelle;Debit;Credit`, dates au format JJMMAA, montants avec une virgule. À créer une seule fois dans Sage : *Fichier > Format import/export paramétrable*, format délimité « ; », première ligne ignorée, et les huit champs dans cet ordre (code journal, date, n° pièce, n° compte général, n° compte tiers, libellé écriture, débit, crédit). Ensuite : *Fichier > Import > Format paramétrable*.
- **Sage 100 : fichier FEC (.txt)** : 18 colonnes séparées par des tabulations, pour les versions de Sage qui importent le FEC (*Fichier > Import > Fichier des écritures comptables*).

Les journaux (AC, CA, BQ…) et les comptes tiers doivent exister dans Sage. Le compte tiers vient du champ « code tiers (Sage) » du fournisseur dans l'administration, sinon de son nom en majuscules (17 caractères). Ce format reste à valider sur un vrai dossier Sage.

## Installer sur un téléphone

Ouvrez l'adresse de ComptaSc dans Chrome sur Android, puis menu ⋮ > « Ajouter à l'écran d'accueil ». Le téléphone doit joindre le serveur en HTTPS (obligatoire pour l'installation, sauf sur `localhost`).

## Lancer l'application

```bash
cd comptasc
python -m venv .venv
source .venv/bin/activate          # Windows : .venv\Scripts\activate
pip install -r requirements-dev.txt
python manage.py migrate
python manage.py donnees_demo       # utilisateur demo / demo-comptasc + 2 pièces d'exemple
python manage.py runserver
```

Ouvrez http://127.0.0.1:8000 et connectez-vous avec `demo` / `demo-comptasc`, ou créez un compte. L'administration Django est sur `/admin/` (créez un superutilisateur avec `python manage.py createsuperuser`).

Pour lire les photos avec Claude :

```bash
export COMPTASC_EXTRACTION=claude
export ANTHROPIC_API_KEY=sk-ant-...
```

Les autres réglages (clé secrète, PostgreSQL, hôtes autorisés) sont listés dans `.env.example`.

## Tests

```bash
python manage.py test pieces
```

## Organisation du code

| Fichier | Rôle |
| --- | --- |
| `pieces/models.py` | Entreprise, Membre (rôle), Journal, Tiers, Pièce, Modèle d'export, Historique |
| `pieces/extraction.py` | Moteurs d'extraction `texte` et `claude` |
| `pieces/services.py` | Import, contrôles, doublons, classement, validation, apprentissage |
| `pieces/syscohada.py` | Comptes proposés, classement automatique, écritures |
| `pieces/exports.py` | Exports Excel (classeur et écritures) et Sage 100 (paramétrable et FEC) |
| `pieces/static/pieces/` | Application installable : service worker, réduction des photos, icônes |
| `pieces/views.py` | Écrans : pièces, import, vérification, journaux, export |
