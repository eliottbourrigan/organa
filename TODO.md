# TODO

Tailles (charge estimée, temps de travail effectif) :
**XS** < 1 h · **S** ≈ une demi-journée · **M** ≈ une journée · **L** 2 à 3 jours · **XL** plus de 3 jours (à découper).

Une ligne par tâche : `- [ ] [S] Verbe + objet — précision (origine : REVIEW 2026-12-11, raccourci, idée…)`.
Cocher quand c'est fait **et** en ligne. Dans chaque rubrique, du plus urgent au moins urgent.

## Bugs

## Prototype en cours (jusqu'au critère « Fini quand » de PITCH.md)

- [x] [S] Remplir PITCH.md et initialiser le projet (STACK.md §17)
- [x] [S] Plan de design (couleurs, polices, mise en page) et écran de référence
- [x] [XL] Connexion, accueil, planning, organigramme, missions, documents, Leia, données de démo
- [ ] [XS] Brancher Leia sur le déploiement Azure (variables ORGANA_AZURE_OPENAI_*) et la tester en vrai
- [ ] [S] Démo locale de bout en bout (critère « Fini quand »)

## Améliorations

- [ ] [S] Première connexion sécurisée : code d'invitation à usage unique au lieu du trigramme seul (raccourci démo)
- [ ] [S] Format des factures avec les équipes ; coordonnées d'IODA (réglage `company_address`, SIRET) (raccourci)
- [ ] [S] Modifier une mission (dates, budget, TJM, couleur) et supprimer une mission sans jours saisis
- [ ] [S] Leia : piège du focus dans la barre latérale (accessibilité clavier) et réponses en flux (streaming)
- [ ] [S] Calendrier maison pour les champs date (police d'Organa) — à décider (REVIEW 2026-12-07)
- [ ] [XS] Erreurs de formulaire sous le champ plutôt qu'en toast (missions, factures)
- [ ] [M] Planning sur mobile : un jour à la fois si 10 colonnes deviennent trop étroites
- [ ] [XS] Menu du planning au-dessus de la sélection quand il y a la place (aujourd'hui souvent en dessous)

## Pistes long terme

- [ ] [M] Acquisition automatique des congés (CP par mois, bascule N → N-1 au 1er juin)
- [ ] [M] Lien avec l'e-mail (invitation, mot de passe oublié)
