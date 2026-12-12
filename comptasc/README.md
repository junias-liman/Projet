# ComptaSc — première version (MVP)

ComptaSc remplace la saisie manuelle des pièces papier : on photographie ou on importe une facture, l'application lit ses champs, le comptable les vérifie, la pièce est classée dans un journal, puis tout part en Excel.

Cahier des charges : https://claude.ai/artifact/3CRTibwzYB3o9Q59gEyhUo

## Ce que fait cette version

| Étape | Ce qui marche |
| --- | --- |
| Capture | Import de PDF, JPG, PNG, WEBP (plusieurs à la fois). Sur téléphone, le bouton ouvre l'appareil photo. Choix du journal au moment du scan, ou classement automatique. |
| Extraction | Type, date, numéro, fournisseur, identifiant fiscal (NIF, NCC, NINEA…), HT, TVA, TTC, taux, devise, mode de paiement. Indice de confiance par champ. Montant manquant recalculé (HT + TVA = TTC). |
| Contrôles | HT + TVA = TTC, date plausible, taux de TVA connu, doublons (même fichier, ou même fournisseur + numéro + montant). |
| Vérification | Écran côte à côte : la pièce à gauche, les champs à droite, champs douteux en jaune. « Valider et passer à la suivante », « Rejeter ». Statuts : à vérifier, validée, exportée, rejetée. |
| Apprentissage | Le compte choisi pour un fournisseur est repris automatiquement pour ses pièces suivantes. |
| Journaux | Journal achat (AC), ventes (VE), caisse (CA, 571), banque (BQ, 521), bordereaux (BO) créés d'office ; le comptable en crée, renomme ou supprime d'autres. |
| Compte SYSCOHADA | Proposé par mots-clés (eau 6051, électricité 6052, carburant 6053, fournitures de bureau 6055, loyer 622, télécoms 628…), sinon 605. |
| Export Excel | « Classeur » : une ligne par pièce, colonnes réglables dans l'administration (modèle d'export). « Écritures » : une ligne par écriture (charge au débit, TVA récupérable 4452, fournisseur 401 ou trésorerie au crédit). Filtre par journal, période, statut. |
| Comptes | Inscription, plusieurs entreprises par compte, rôles administrateur, comptable, assistant (scan seul), lecteur. Chaque entreprise ne voit que ses pièces. Historique des actions. |

## Choix faits pour avancer (à relire)

Liman a laissé ces points ouverts ; voici ce qui a été retenu, tout est modifiable.

1. **Devise : XOF** (franc CFA UEMOA), confirmée par Liman. XAF et autres devises restent possibles par entreprise.
2. **Pays de lancement : non fixé.** Le pays est un simple champ de l'entreprise. TVA par défaut **18 %** (taux de la plupart des pays UEMOA), réglable par entreprise. Fuseau horaire par défaut `Africa/Abidjan`.
3. **Cible : le comptable** (salarié ou cabinet). Un cabinet gère plusieurs clients en créant une entreprise par client.
4. **Support : application web** utilisable sur ordinateur et téléphone. Pas encore d'application installable (PWA) ni de mode hors ligne : c'est la prochaine étape.
5. **Moteur d'extraction : deux moteurs interchangeables.**
   - `texte` (par défaut) : lit le texte des PDF numériques, gratuit et hors ligne. Il ne lit pas les photos ; le comptable saisit alors les champs à l'écran de vérification.
   - `claude` : envoie la pièce à l'API Claude (modèle `claude-opus-5-5`), qui lit photos, manuscrit et tampons. Il faut une clé `ANTHROPIC_API_KEY` et cela coûte quelques francs par pièce. En cas d'erreur, l'application retombe sur le moteur `texte`.
6. **Base de données : SQLite** pour développer, **PostgreSQL** dès que `POSTGRES_DB` est défini (comme le prévoit le cahier des charges).
7. **Extraction synchrone** : la lecture se fait pendant l'import. Une file de tâches (Celery + Redis) viendra quand les volumes l'exigeront.
8. **Bootstrap est livré avec l'application** (pas de CDN), pour que l'interface s'affiche même avec une connexion faible.
9. **Comptes SYSCOHADA proposés : à faire relire par un comptable** avant la mise en production (fichier `pieces/syscohada.py`).
10. **Dossier séparé** : tout ComptaSc vit dans `comptasc/` ; l'ancien projet de pressing (branche `master`) n'est pas touché.

## Pas encore fait (prochaines étapes)

- Application installable (PWA) et file d'attente hors ligne des photos.
- Recadrage et compression des photos sur le téléphone (< 300 Ko par page).
- Export PDF des pièces avec récapitulatif.
- Mesurer la précision de l'extraction sur 30 à 50 vraies pièces anonymisées.
- Importer le vrai classeur Excel d'un comptable comme modèle d'export.
- Génération de factures (V2).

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
| `pieces/exports.py` | Exports Excel (classeur et écritures) |
| `pieces/views.py` | Écrans : pièces, import, vérification, journaux, export |
