# InfraDash : de la maquette au vrai — conception

Accord de l'utilisateur le 31/12/2026, sur la maquette puis sur ce plan. Ce document est la copie publique de la conception : les noms de
pièces, d'appareils et de personnes en sont retirés.

## But

L'interface actuelle montre trop d'informations, avec des doublons et peu d'actions. La nouvelle montre d'abord l'état général, puis ce qui
demande une décision, autour d'une représentation 3D de la vraie baie. Elle s'installe à côté de l'ancienne, sur `/neuf/`, en six livraisons.
L'InfraDash actuel ne bouge pas avant la dernière.

## Les six livraisons

| N° | Livraison | Ce qu'on voit | Boutons qui agissent |
|---|---|---|---|
| 1 | Le socle | baie en 3D, sphère d'état avec la note, menu repliable, fiches des machines avec leurs vraies valeurs | aucun, lecture seule |
| 2 | Aujourd'hui | ce qu'InfraDash peut réparer, ce qui revient à l'utilisateur, les tâches de la nuit | lancer, programmer, annuler, remettre à plus tard |
| 3 | Machines | disques, carte graphique, array, onduleur, conteneurs | les mêmes, quand InfraDash en propose une pour la machine ou le conteneur |
| 4 | Réseau | flux animés, appareils en cartes, câbles ; corrections du code serveur (icônes, familles, doublons, unités) | nommer un appareil, le ranger dans une pièce, scanner |
| 5 | Historique | note jour par jour, courbes de 24 heures à 30 jours, alertes, journal | ranger une alerte, choisir où partent les notifications |
| 6 | La bascule | la nouvelle interface devient la page d'accueil | l'ancienne reste à `/ancien/` |

La maquette ne couvrait pas tout. Décision du 01/01/2027, après le retour de l'utilisateur (« certaines actions me renvoient vers l'ancienne
version de l'app ») : vulnérabilités, flux sortants, ports, assistant et mandats du pilote sont repris aussi, avant la bascule. Plus aucun bouton
de la nouvelle interface ne mène à l'ancienne. Les livraisons 2, 3 et 5 arrivent ensemble, puis le réseau, puis ces dernières vues.

## Ce qui ne change pas

Les collecteurs, les alertes, Telegram, le pilote, la vue murale (`kiosk.html`) et le widget.

## Ce que les boutons ont le droit de faire

Exactement ce qu'InfraDash sait déjà faire, rien de plus : nouvelle télécommande, même moteur, aucun nouveau droit.

- Chaque action passe par une fiche : ce qui va se passer, durée de coupure, retour arrière. Puis la phrase secrète, comme aujourd'hui.
- « Corrigé » seulement si la machine a été relue. Sinon « à confirmer ».
- Immich : « Redémarrer » est le seul bouton possible. Mise à jour et recréation restent sans bouton, InfraDash ne pouvant pas vérifier la sauvegarde.
- Donnée absente : « – », jamais 0. Un jour rouge, les machines arrêtées sont « éteintes, prévu », pas en panne.

## Choix techniques

| Choix | Pourquoi | Équivalent côté infra |
|---|---|---|
| Python et JavaScript simples, sans React ni pnpm | rien à compiler sur le homelab, un `git pull` suffit | un script Bash lisible plutôt qu'un binaire à recompiler |
| three.js 0.188.0, déposé une fois dans le dépôt | dessine la 3D ; version figée, licence MIT, aucun appel à Internet | une image Docker au tag figé |
| Un fichier « traducteur » entre l'API et l'écran (`donnees.js`) | un seul endroit à corriger si une donnée change, testable sans machine | un reverse proxy |
| Trois niveaux de finesse 3D, avec baisse automatique | les écrans n'ont pas la même puissance | un mode dégradé plutôt qu'une panne |

Sans 3D disponible, une image fixe remplace la scène et tout le reste fonctionne.

## Approches écartées

- **Remplacer l'interface d'un coup** : pas de comparaison possible, retour arrière plus lourd.
- **React ou un modèle acheté** : une chaîne de compilation à entretenir pour une seule application.
- **Une maison en 3D avec un modèle par appareil** : illisible au-delà d'une dizaine d'appareils ; les cartes par pièce sont gardées.

## Risques et retour arrière

| Risque | Parade |
|---|---|
| La 3D rame sur un écran | compteur sur `/neuf/?mesure=1` dès la livraison 1 ; sous 30 images par seconde, on allège avant de continuer |
| Un chiffre faux | les deux interfaces lisent la même API : comparaison côte à côte avant la bascule |
| Une action lancée par erreur | fiche, puis phrase secrète, puis contrôles actuels du serveur ; aucun raccourci ajouté |
| Un déploiement raté | retour au commit précédent (commandes dans `README.md`) |

Aucune base ni aucun réglage n'est modifié par la refonte, donc aucune sauvegarde n'est à restaurer.
