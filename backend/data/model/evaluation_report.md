# Rapport d'évaluation — hc-v3+cal-20261222-0019

Date : 2026-12-22T00:19:31.381526+00:00  
Méthode : Recherche par similarité (k plus proches voisins, agrégation par organisme) + confiance calibrée par régression logistique sur le jeu de validation + abstention.

## Données

- description : Jeu SYNTHÉTIQUE de démonstration : 8 organismes, 4 types d'inconnus, groupes de provenance séparés (bibliothèque / validation / test).
- library_images : 360
- library_classes : 10
- val_images : 26
- val_records : 396
- test_records : 396
- excluded_leaking_images : 0

## Seuils (choisis sur le jeu de VALIDATION uniquement)

- Seuil hors domaine (similarité du plus proche voisin) : 0.5252
- Confiance minimale pour proposer une correspondance : 0.6736 (précision cible 95%)
- Confiance « élevée » : 0.7196
- Qualité : netteté minimale 5.83, contraste minimal 10.0

## Classification (jeu de TEST, images propres, organismes connus)

- Exactitude top-1 : 90.8% — top-3 : 100.0% (n = 120)

| Organisme | Précision | Rappel | F1 | n |
|---|---|---|---|---|
| Artefacts : bulles d'air | 1.00 | 1.00 | 1.00 | 12 |
| Babesia spp. | 0.89 | 0.67 | 0.76 | 12 |
| Demodex canis | 1.00 | 1.00 | 1.00 | 12 |
| Eimeria spp. | 0.86 | 1.00 | 0.92 | 12 |
| Frottis sanguin sans parasite visible | 0.73 | 0.92 | 0.81 | 12 |
| Malassezia pachydermatis | 1.00 | 1.00 | 1.00 | 12 |
| Microsporum canis | 1.00 | 1.00 | 1.00 | 12 |
| Strongylida (œufs de type strongle) | 1.00 | 0.58 | 0.74 | 12 |
| Toxocara spp. (T. canis, T. cati) | 0.75 | 1.00 | 0.86 | 12 |
| Trichuris spp. | 1.00 | 0.92 | 0.96 | 12 |

### Matrice de confusion (vrai → prédit)

- Artefacts : bulles d'air → Artefacts : bulles d'air : 12
- Babesia spp. → Babesia spp. : 8, Frottis sanguin sans parasite visible : 4
- Demodex canis → Demodex canis : 12
- Eimeria spp. → Eimeria spp. : 12
- Frottis sanguin sans parasite visible → Frottis sanguin sans parasite visible : 11, Babesia spp. : 1
- Malassezia pachydermatis → Malassezia pachydermatis : 12
- Microsporum canis → Microsporum canis : 12
- Strongylida (œufs de type strongle) → Toxocara spp. (T. canis, T. cati) : 3, Eimeria spp. : 2, Strongylida (œufs de type strongle) : 7
- Toxocara spp. (T. canis, T. cati) → Toxocara spp. (T. canis, T. cati) : 12
- Trichuris spp. → Toxocara spp. (T. canis, T. cati) : 1, Trichuris spp. : 11

## Décision avec abstention (jeu de TEST)

- Images propres connues : couverture 60.8%, exactitude des propositions 1.0, propositions erronées 0 — {'uncertain': 44, 'out_of_domain': 3, 'match': 73}
- Organismes inconnus / artefacts : taux d'abstention 1.0 (n = 36) — {'pollen': {'out_of_domain': 12, 'poor_quality': 4, 'uncertain': 2}, 'debris': {'out_of_domain': 6, 'poor_quality': 8, 'uncertain': 4}}
- Images dégradées « flou_fort » : {'poor_quality': 120} ; propositions erronées : 0
- Images dégradées « sous_exposition » : {'poor_quality': 120} ; propositions erronées : 0

## Limites

- ATTENTION : 360 images de la bibliothèque sont SYNTHÉTIQUES. Ces résultats démontrent la méthode, PAS une performance clinique.
- Les métriques ne valent que pour la distribution du jeu évalué ; elles ne garantissent pas les performances sur d'autres microscopes, préparations ou organismes.
- La confiance est calibrée image par image ; pour une analyse à plusieurs images, elle reste indicative.
- Les organismes absents de la bibliothèque ne peuvent jamais être proposés : le système doit alors s'abstenir (taux d'abstention sur inconnus ci-dessus).
