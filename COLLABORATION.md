# COLLABORATION

Journal de tout ce qui est fait sur le projet, en particulier les décisions techniques. Il sert à ne jamais se
poser deux fois la même question : le lire avant de commencer une session, ajouter une entrée à la fin.
La plus récente en haut. Une décision qui s'écarte d'un défaut de STACK.md (§5) est obligatoirement notée ici.

Format d'une entrée :

```
## AAAA-MM-JJ — sujet (qui)

- Fait : ce qui a changé, du point de vue de l'utilisateur puis des données (tables, routes, tâches).
- Décision : ce qui a été choisi — pourquoi — ce qui a été écarté.
- Question ouverte : ce qui reste à trancher, et par qui.
- À suivre : → TODO.md
```

<!-- entrées -->

## 2026-12-07 — Congé sur trois lignes, bordure de page (Claude, pour Eliott)

- Planning : un congé, quel qu'il soit, est un seul bloc qui couvre Réalisé, Staffé et Présence (contour compris).
  Décision : poser un congé efface aussi la présence de la case (le staffing l'était déjà) ; une présence ou un
  staffing sur un congé est refusé. Sur un congé, seules les cases du Réalisé restent cliquables.
- `.page` reçoit une bordure grise à gauche et à droite dès que l'écran laisse des marges (81rem et plus).

## 2026-12-07 — Présence fusionnée, animation au remplissage (Claude, pour Eliott)

- Planning : les demi-journées successives au même lieu forment un seul rectangle gris clair ; libellé à côté de
  l'icône dès 2 demi-journées (`_presence`). Après un choix dans le menu, les blocs remplis se déploient depuis
  la gauche (260 ms) : le serveur les marque `is-new` à partir des cases envoyées (`_mark_new`), aucun état
  côté navigateur.

## 2026-12-07 — Sélection en un seul cadre (Claude, pour Eliott)

- Planning : la sélection est un seul cadre qui englobe la plage et glisse vers sa nouvelle taille (140 ms,
  courbe avec léger dépassement ; coupé si mouvement réduit). Calculé en JS depuis la position des cases ;
  les cases sélectionnées portent `aria-pressed`. La ligne Réalisé est 50 % plus haute que les deux autres.
- Décision (Eliott) : on travaille désormais directement sur `main`.

## 2026-12-07 — Contours de compte, jauges en jours, police mono (Claude, pour Eliott)

- Planning : le trigramme du client s'affiche au-dessus du nom de la mission. Les demi-journées d'un même compte
  (réalisé ou staffé, lignes 1 et 2) qui se touchent forment une zone ; un seul contour fin entoure toute la zone
  et passe au-dessus des trous (ex. staffé partout sauf mercredi : le mercredi non staffé reste dans le contour).
  Calcul côté serveur (`_regions`, `_outlines` dans routes/planning.py), un trait par côté de case en bordure.
- Jauges : chaque jour est un rectangle plat arrondi, coupé en deux demi-journées (`segments()` dans web.py,
  macro `segs`). Au-delà de la limite, les jours passent en rouge.
- Décision : DM Mono (300 et 400, SIL OFL, via vendor.toml) remplace Geist Mono, jugée peu élégante ; graisse
  300 par défaut pour trigrammes et codes.
- Question toujours ouverte : sélecteur de date maison ou natif (la police du calendrier natif ne se règle pas).

## 2026-12-07 — Premières corrections après essai (Claude, pour Eliott)

- Fait : police à chasse fixe Geist Mono (trigrammes, codes) à la place de la monospace système ; `tzdata` en
  dépendance (Windows n'a pas la base des fuseaux) ; planning avec les lignes « Réalisé » et « Staffé », le nom
  de la mission dans les cases, des blocs fusionnés (réalisé = staffé → une case sur deux lignes ; demi-journées
  successives identiques → une case) ; flèches fines dans les accès rapides ; bouton « Demander à Leia » ; Leia
  agit sans demander de confirmation (route `/api/leia` seule).
- Correction : `sqlite3.ProgrammingError` (connexion créée dans un thread, utilisée dans un autre) — FastAPI peut
  ouvrir la connexion (dépendance) et l'utiliser (route) dans deux threads ; `check_same_thread=False` dans
  `db.connect`, une connexion restant propre à une requête.
- Décision : le planning a deux couches dans la même grille CSS — les blocs affichés (fusionnés, sans clic) et une
  case transparente par demi-journée et par ligne pour sélectionner. La sélection reste par demi-journée, même sur
  une case fusionnée — alternative écartée : rendre les blocs cliquables, qui empêchait d'ajuster le staffé seul.
- Décision : lib Geist Mono 5.3.1 (OFL, @fontsource-variable, woff2 latin) ajoutée à vendor.toml — plus fine et
  régulière que Consolas ; écartée : garder Inter partout (trigrammes moins alignés).
- Question ouverte : le calendrier qui s'ouvre sur les champs date est dessiné par le navigateur, sa police ne se
  règle pas en CSS ; le remplacer par un calendrier maison si on y tient (Eliott).


## 2026-12-07 — Premier prototype complet (Claude, pour Eliott)

- Fait : connexion (trigramme + mot de passe), accueil (actualités, liens, état de la semaine, équipe, congés à
  valider), planning (semaine par demi-journée : travail, staffing, présence ; sélection au glisser ; budgets ;
  soldes), organigramme, missions et répartition (leaders), factures (leaders), Leia (barre latérale, Azure OpenAI).
  Tables : consultant, client, mission, assignment, halfday, leave_balance, news, invoice, help_seen, attempt.
  Données de démo : `uv run organa seed`.
- Décision : règles de gestion validées avec Eliott — un manager gère toute son équipe en dessous et fait tout ce
  que le consultant peut faire ; seuls les leaders valident les congés, créent missions et factures, publient les
  actualités ; un congé modifié repasse « demandé » ; maladie validée d'office ; pas de congé au-delà du solde ;
  staffing = 0,5 j par demi-journée, refusé au-delà des jours affectés, du max semaine/mois du consultant ou du
  budget de la mission sur sa période ; quand le travail ne peut pas être staffé, la case est hachurée ; une
  période facturée est verrouillée ; lundi-vendredi, fériés français calculés et grisés.
- Décision (écart à STACK.md §5/§8) : mot de passe maison (scrypt de la stdlib, cookie de session signé HMAC)
  plutôt que lien magique, et pas de code d'accès partagé — demande d'Eliott (comptes créés à la main, démo) ;
  5 échecs par IP → 15 min de blocage. Première connexion : celui qui connaît le trigramme choisit le mot de passe,
  acceptable pour une démo, à revoir avant un vrai usage.
- Décision : dépendance `httpx` passée en production pour appeler Azure OpenAI (REST Chat Completions + function
  calling, comme Toucan), plutôt que le SDK `openai` — quelques lignes suffisent. Les outils de Leia appellent les
  mêmes fonctions métier que les routes, où les droits sont vérifiés (`people.Forbidden`) ; toute écriture est
  confirmée par l'utilisateur ; l'historique vit dans la page, rien n'est stocké.
- Décision : erreurs de formulaire et refus métier en toast (texte du serveur, 403) plutôt que sous le champ :
  un seul chemin pour les clics et pour Leia.
- Design : fond blanc #ffffff, encre #0b0b0c, gris #6b6b70, traits #e7e7ea, lavis #f6f6f7, un accent indigo
  #3b2bff (moi, sélection, aujourd'hui, Leia) ; 8 teintes pâles fond/encre pour missions et avatars. Inter pour
  le texte, monospace système pour trigrammes et codes. Écrans en panneaux séparés par des traits fins (grille
  « suisse »), seuls les boutons sont arrondis. Hachures = pas encore acquis (non staffé, congé demandé, férié).
  Seul endroit audacieux : le nom Organa en très grand sur la connexion.
  ```
  ┌ Organa IODA │ Accueil │ Planning │ Organigramme │ Missions │ Documents │      (Leia) (CMA) ┐
  ├──────────────────────────────────────────────────────────────────────────────────────────┤
  │ Titre                                                               contexte (sélecteur) │
  ├───────────────────────────────────────────────────────────┬──────────────────────────────┤
  │ panneau principal                                         │ panneau secondaire           │
  └───────────────────────────────────────────────────────────┴──────────────────────────────┘
  ```
- Décision : CLAUDE.md ne parle plus de semaines de revue alternées (Eliott : ce n'est pas le fonctionnement ici).
- Question ouverte (Eliott) : coordonnées d'IODA sur les factures (adresse, SIRET) — lues dans le réglage
  `company_address` s'il existe ; format des documents à ajuster avec les équipes.
- À suivre : → TODO.md

## 2026-12-07 — Création

- Projet `organa` initialisé depuis friponetgalopin/boilerplate v1.5.2, domaine `organa.ebgn.fr`.

