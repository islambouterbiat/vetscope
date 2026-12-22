"""Fiches de démonstration de la bibliothèque.

Contenu rédigé à partir de connaissances générales de parasitologie et de
mycologie vétérinaires. IL DOIT ÊTRE RELU ET VALIDÉ PAR UN EXPERT avant tout
usage réel. Les références bibliographiques sont indiquées à titre d'orientation.
"""

DEMO_NOTE = (
    "FICHE DE DÉMONSTRATION — contenu rédigé à partir de connaissances générales, à relire et "
    "valider par un expert avant usage réel. Les images associées sont SYNTHÉTIQUES (générées par "
    "programme) et ne constituent pas des références diagnostiques."
)

REFS_PARASITO = (
    "Taylor M.A., Coop R.L., Wall R.L. — Veterinary Parasitology (Wiley-Blackwell).\n"
    "Zajac A.M., Conboy G.A. et al. — Veterinary Clinical Parasitology (Wiley-Blackwell).\n"
    "Bowman D.D. — Georgis' Parasitology for Veterinarians (Elsevier)."
)
REFS_MYCO = (
    "Quinn P.J. et al. — Veterinary Microbiology and Microbial Disease (Wiley-Blackwell).\n"
    "Miller W.H., Griffin C.E., Campbell K.L. — Muller & Kirk's Small Animal Dermatology (Elsevier)."
)

ORGANISMS = [
    {
        "key": "strongyle",
        "scientific_name": "Strongylida (œufs de type strongle)",
        "common_name": "Strongles gastro-intestinaux",
        "category": "parasite",
        "group_name": "Nématodes — Strongylida",
        "species": ["bovine", "ovine", "caprine"],
        "sample_types": ["feces"],
        "morphology": "Œuf ellipsoïde à coque fine et lisse, contenant une morula (16 à 32 blastomères) "
                      "à l'émission. Les genres (Haemonchus, Teladorsagia, Trichostrongylus, Cooperia, "
                      "Oesophagostomum…) ne sont pas différenciables de façon fiable sur l'œuf seul.",
        "morphology_features": [
            "Forme ellipsoïde à pôles arrondis",
            "Coque fine, lisse et incolore",
            "Morula de 16 à 32 blastomères",
            "Espace clair entre la morula et la coque",
            "Taille d'environ 70–100 × 40–50 µm",
        ],
        "size_range": "≈ 70–100 × 40–50 µm",
        "preparation_techniques": "Flottaison (NaCl saturé, sulfate de zinc) ; méthode de McMaster pour le "
                                  "dénombrement (OPG).",
        "staining": "Aucune (examen à l'état frais)",
        "magnification": "×100 à ×400",
        "diseases": "Strongyloses gastro-intestinales des ruminants ; haemonchose.",
        "clinical_signs": "Amaigrissement, diarrhée, baisse de production ; anémie et œdème sous-glossien "
                          "en cas d'haemonchose.",
        "differentials": "Nematodirus spp. (œufs beaucoup plus grands, 150–230 µm, 4–8 blastomères) ; "
                         "Strongyloides papillosus (petit œuf larvé) ; œufs d'autres strongles (genres "
                         "indiscernables à l'œuf).",
        "confirmation_methods": "Coproculture et identification des larves L3 ; PCR (métabarcoding) ; "
                                "dénombrement McMaster pour l'interprétation quantitative.",
    },
    {
        "key": "toxocara",
        "scientific_name": "Toxocara spp. (T. canis, T. cati)",
        "common_name": "Ascarides du chien et du chat",
        "category": "parasite",
        "group_name": "Nématodes — Ascaridida",
        "species": ["canine", "feline"],
        "sample_types": ["feces"],
        "morphology": "Œuf subsphérique à coque épaisse, brune et alvéolée (aspect « piqueté »), contenant "
                      "une cellule unique sombre occupant presque tout l'œuf.",
        "morphology_features": [
            "Forme subsphérique",
            "Coque épaisse, brune, à surface alvéolée",
            "Contenu unicellulaire sombre remplissant l'œuf",
            "Taille d'environ 75–90 µm (T. canis) ; 65–75 µm (T. cati)",
        ],
        "size_range": "≈ 65–90 µm",
        "preparation_techniques": "Flottaison (NaCl, nitrate de sodium, sulfate de zinc).",
        "staining": "Aucune",
        "magnification": "×100 à ×400",
        "diseases": "Toxocarose (ascaridose) ; zoonose : larva migrans viscérale et oculaire chez l'humain.",
        "clinical_signs": "Jeunes animaux : abdomen distendu, retard de croissance, poil terne, vomissements "
                          "de vers, diarrhée.",
        "differentials": "Toxascaris leonina (coque lisse, contenu clair) ; œufs d'Ancylostomatidés ; "
                         "pseudoparasites (œufs ingérés par coprophagie).",
        "confirmation_methods": "Morphométrie ; PCR pour distinguer T. canis de T. cati ; examens "
                                "coproscopiques répétés.",
    },
    {
        "key": "trichuris",
        "scientific_name": "Trichuris spp.",
        "common_name": "Trichures",
        "category": "parasite",
        "group_name": "Nématodes — Enoplida",
        "species": ["canine", "bovine", "ovine", "caprine"],
        "sample_types": ["feces"],
        "morphology": "Œuf en forme de citron ou de tonnelet, brun-jaune, à coque épaisse et lisse, muni de "
                      "deux bouchons polaires symétriques. Non embryonné à l'émission.",
        "morphology_features": [
            "Forme en citron / tonnelet",
            "Coque épaisse, lisse, brun-jaune",
            "Deux bouchons polaires symétriques et saillants",
            "Contenu granuleux non segmenté",
            "Taille d'environ 70–90 × 30–42 µm (T. vulpis)",
        ],
        "size_range": "≈ 70–90 × 30–42 µm",
        "preparation_techniques": "Flottaison avec solution dense (sucrose, sulfate de zinc) — œufs lourds.",
        "staining": "Aucune",
        "magnification": "×100 à ×400",
        "diseases": "Trichurose.",
        "clinical_signs": "Diarrhée du gros intestin avec mucus et parfois sang, ténesme, perte de poids.",
        "differentials": "Capillaria / Eucoleus spp. (bouchons asymétriques, coque striée ou ponctuée, plus "
                         "petits) ; œufs de Trichosomoides.",
        "confirmation_methods": "Examens coproscopiques répétés (excrétion intermittente) ; morphométrie ; "
                                "PCR si nécessaire.",
    },
    {
        "key": "eimeria",
        "scientific_name": "Eimeria spp.",
        "common_name": "Coccidies (oocystes)",
        "category": "parasite",
        "group_name": "Protozoaires — Apicomplexa",
        "species": ["poultry", "bovine", "ovine", "caprine"],
        "sample_types": ["feces"],
        "morphology": "Oocyste ovoïde à ellipsoïde, paroi fine et lisse (parfois micropyle et coiffe "
                      "polaire), contenant un sporonte unique à l'émission. Après sporulation : 4 sporocystes "
                      "à 2 sporozoïtes chacun.",
        "morphology_features": [
            "Petit oocyste ovoïde à ellipsoïde",
            "Paroi fine, lisse, à double contour",
            "Sporonte unique arrondi (oocyste non sporulé)",
            "Taille d'environ 10–45 µm selon l'espèce",
            "Nombreux oocystes par champ en cas d'infestation",
        ],
        "size_range": "≈ 10–45 µm",
        "preparation_techniques": "Flottaison ; méthode de McMaster (OPG) ; sporulation en bichromate de "
                                  "potassium 2,5 % pour l'identification d'espèce.",
        "staining": "Aucune",
        "magnification": "×400",
        "diseases": "Coccidiose (eimériose).",
        "clinical_signs": "Diarrhée parfois hémorragique, retard de croissance, déshydratation, mortalité "
                          "chez les jeunes (volailles, veaux, agneaux, chevreaux).",
        "differentials": "Cystoisospora spp. chez les carnivores (2 sporocystes à 4 sporozoïtes) ; "
                         "Cryptosporidium spp. (4–6 µm, Ziehl-Neelsen modifié) ; levures ; grains de pollen.",
        "confirmation_methods": "Sporulation et morphométrie ; dénombrement McMaster ; lésions "
                                "nécropsiques (volailles) ; PCR d'espèce.",
    },
    {
        "key": "babesia",
        "scientific_name": "Babesia spp.",
        "common_name": "Piroplasmes (babésiose)",
        "category": "parasite",
        "group_name": "Protozoaires — Piroplasmida",
        "species": ["canine", "bovine"],
        "sample_types": ["blood"],
        "morphology": "Parasites intra-érythrocytaires. Grandes babésies (≈ 3–5 µm : B. canis, B. vogeli, "
                      "B. bigemina) souvent en paires piriformes réunies par leur pointe ; petites formes "
                      "(≈ 1–2,5 µm : B. gibsoni, B. bovis).",
        "morphology_features": [
            "Inclusions intra-érythrocytaires",
            "Formes piriformes (en poire), souvent par paires",
            "Cytoplasme bleu pâle et chromatine violette (MGG / Giemsa)",
            "Plusieurs hématies parasitées par champ en phase aiguë",
        ],
        "size_range": "≈ 1–5 µm selon l'espèce",
        "preparation_techniques": "Frottis sanguin mince, idéalement de sang capillaire (pointe de l'oreille).",
        "staining": "May-Grünwald-Giemsa, Giemsa, Diff-Quik",
        "magnification": "×1000 (immersion)",
        "diseases": "Babésiose (piroplasmose), transmise par les tiques.",
        "clinical_signs": "Fièvre, abattement, anémie hémolytique, hémoglobinurie, ictère, thrombopénie.",
        "differentials": "Theileria spp. (bovins) ; Anaplasma marginale (inclusions marginales non "
                         "piriformes) ; hémoplasmes (épicytaires) ; corps de Howell-Jolly ; précipités de "
                         "colorant ; plaquettes superposées aux hématies.",
        "confirmation_methods": "PCR (identification d'espèce) ; sérologie ; examen de plusieurs frottis.",
    },
    {
        "key": "demodex",
        "scientific_name": "Demodex canis",
        "common_name": "Demodex du chien",
        "category": "parasite",
        "group_name": "Arthropodes — Acariens",
        "species": ["canine"],
        "sample_types": ["skin"],
        "morphology": "Acarien allongé en forme de cigare, avec 4 paires de pattes courtes et trapues dans le "
                      "tiers antérieur et un opisthosome strié transversalement.",
        "morphology_features": [
            "Corps allongé en forme de cigare",
            "4 paires de pattes courtes dans le tiers antérieur",
            "Opisthosome long, strié transversalement",
            "Longueur adulte d'environ 170–250 µm",
        ],
        "size_range": "≈ 170–250 µm (adulte)",
        "preparation_techniques": "Raclage cutané profond (jusqu'à la rosée sanguine) dans l'huile de "
                                  "paraffine ; trichogramme ; scotch test après pression cutanée.",
        "staining": "Aucune",
        "magnification": "×40 à ×100",
        "diseases": "Démodécie (démodicose) localisée ou généralisée.",
        "clinical_signs": "Alopécie, érythème, comédons, squames, pyodermite secondaire ; pododémodécie.",
        "differentials": "Demodex injai (plus long) ; Demodex cornei (court) ; Sarcoptes scabiei (corps "
                         "arrondi) ; Cheyletiella spp.",
        "confirmation_methods": "Raclages multiples avec comptage des stades (adultes, nymphes, larves, œufs) ; "
                                "biopsie cutanée si nécessaire.",
    },
    {
        "key": "malassezia",
        "scientific_name": "Malassezia pachydermatis",
        "common_name": "Levure Malassezia",
        "category": "fungus",
        "group_name": "Levures",
        "species": ["canine", "feline"],
        "sample_types": ["skin", "mycology"],
        "morphology": "Levure lipophile ovale ou en « cacahuète » / « empreinte de pas » (bourgeonnement "
                      "monopolaire à large base), très basophile, souvent en amas sur les kératinocytes.",
        "morphology_features": [
            "Petites levures ovales ou en cacahuète",
            "Bourgeonnement monopolaire à large base",
            "Coloration violet foncé (Diff-Quik)",
            "Amas sur ou autour des kératinocytes",
            "Taille d'environ 3–8 µm",
        ],
        "size_range": "≈ 3–8 µm",
        "preparation_techniques": "Cytologie cutanée (calque, scotch test) ou auriculaire.",
        "staining": "Diff-Quik",
        "magnification": "×1000 (immersion)",
        "diseases": "Dermatite et otite à Malassezia.",
        "clinical_signs": "Prurit, érythème, séborrhée grasse, lichénification, hyperpigmentation, odeur rance.",
        "differentials": "Cocci bactériens (≈ 1 µm, ronds) ; précipités de colorant ; granules de mélanine.",
        "confirmation_methods": "Interprétation semi-quantitative en fonction du contexte clinique ; culture "
                                "(milieu de Dixon modifié) rarement nécessaire.",
        "references": REFS_MYCO,
    },
    {
        "key": "microsporum",
        "scientific_name": "Microsporum canis",
        "common_name": "Dermatophyte (teigne)",
        "category": "fungus",
        "group_name": "Dermatophytes",
        "species": ["canine", "feline"],
        "sample_types": ["mycology"],
        "morphology": "En culture : macroconidies fusiformes à paroi épaisse et échinulée, comportant "
                      "6 à 15 logettes ; microconidies piriformes rares. Sur le poil : arthrospores ectothrix.",
        "morphology_features": [
            "Macroconidies fusiformes (en fuseau)",
            "Paroi épaisse et rugueuse (échinulée)",
            "6 à 15 logettes séparées par des cloisons",
            "Hyphes septées associées",
            "Taille d'environ 35–110 × 12–25 µm",
        ],
        "size_range": "≈ 35–110 × 12–25 µm (macroconidies)",
        "preparation_techniques": "Culture (Sabouraud, DTM) puis montage au bleu coton au lactophénol ; "
                                  "trichogramme éclairci au KOH.",
        "staining": "Bleu coton au lactophénol",
        "magnification": "×100 à ×400",
        "diseases": "Dermatophytose (teigne) ; zoonose.",
        "clinical_signs": "Alopécie circulaire, squames, poils cassés, folliculite ; portage asymptomatique "
                          "fréquent chez le chat.",
        "differentials": "Nannizzia gypsea (ex-M. gypseum : macroconidies à paroi fine, 4–6 logettes) ; "
                         "Trichophyton mentagrophytes (macroconidies en cigare rares, microconidies en grappes).",
        "confirmation_methods": "Lampe de Wood (fluorescence d'une partie des souches) ; culture sur DTM ou "
                                "Sabouraud ; PCR.",
        "references": REFS_MYCO,
    },
]

# Références « négatives » (catégorie « autre ») : aspect normal ou artefacts.
ORGANISMS += [
    {
        "key": "sang_normal",
        "scientific_name": "Frottis sanguin sans parasite visible",
        "common_name": "Aspect normal (référence négative)",
        "category": "other",
        "group_name": "Références négatives / aspect normal",
        "species": ["canine", "bovine", "ovine", "caprine", "feline"],
        "sample_types": ["blood"],
        "morphology": "Hématies de forme et de coloration régulières, sans inclusion intra-érythrocytaire ; "
                      "leucocytes possibles. Sert de référence pour ne pas sur-identifier un parasite.",
        "morphology_features": ["Hématies sans inclusion", "Pâleur centrale régulière",
                                "Absence de formes piriformes"],
        "preparation_techniques": "Frottis sanguin mince.",
        "staining": "May-Grünwald-Giemsa, Diff-Quik",
        "magnification": "×1000 (immersion)",
        "differentials": "Babésiose à faible parasitémie (examiner plusieurs champs et le bord du frottis) ; "
                         "hémoplasmes ; Anaplasma.",
        "confirmation_methods": "Un frottis négatif n'exclut pas une infection : PCR si suspicion clinique.",
    },
    {
        "key": "bulles_air",
        "scientific_name": "Artefacts : bulles d'air",
        "common_name": "Artefact de préparation",
        "category": "other",
        "group_name": "Artefacts et pseudoparasites",
        "species": ["bovine", "ovine", "caprine", "canine", "feline", "poultry"],
        "sample_types": ["feces"],
        "morphology": "Cercles parfaitement ronds, à bord épais et sombre et centre très lumineux, de tailles "
                      "très variables, sans structure interne.",
        "morphology_features": ["Contour circulaire épais et sombre", "Centre réfringent",
                                "Tailles très variables", "Aucune structure interne"],
        "preparation_techniques": "Toute préparation entre lame et lamelle.",
        "staining": "Aucune",
        "magnification": "×100 à ×400",
        "differentials": "Œufs à coque épaisse (Toxocara) ; kystes ; gouttelettes lipidiques.",
        "confirmation_methods": "Variation de la mise au point (la bulle change d'aspect) ; refaire la "
                                "préparation en évitant les bulles.",
    },
]

DRAFT_ORGANISMS = [
    {
        "scientific_name": "Giardia duodenalis",
        "common_name": "Giardia (kystes)",
        "category": "parasite",
        "group_name": "Protozoaires — Diplomonadida",
        "species": ["canine", "feline", "bovine"],
        "sample_types": ["feces"],
        "status": "pending_review",
        "morphology": "Kystes ovoïdes d'environ 8–12 µm, à paroi fine, contenant 2 à 4 noyaux et des "
                      "fibres axiales. Trophozoïtes piriformes binucléés dans les selles diarrhéiques fraîches.",
        "morphology_features": ["Kyste ovoïde de 8–12 µm", "2 à 4 noyaux", "Fibres axiales (axonèmes)"],
        "preparation_techniques": "Flottaison au sulfate de zinc avec centrifugation ; examen direct (trophozoïtes).",
        "confirmation_methods": "Antigène fécal (ELISA, immunochromatographie) ; IFD ; PCR.",
    },
    {
        "scientific_name": "Sarcoptes scabiei",
        "common_name": "Agent de la gale sarcoptique",
        "category": "parasite",
        "group_name": "Arthropodes — Acariens",
        "species": ["canine", "bovine", "ovine", "caprine"],
        "sample_types": ["skin"],
        "status": "draft",
        "morphology": "Acarien à corps arrondi (≈ 200–400 µm), pattes courtes, ventouses sur pédicelles longs "
                      "non articulés.",
        "morphology_features": ["Corps arrondi", "Pattes courtes", "Épines dorsales"],
        "preparation_techniques": "Raclages cutanés superficiels multiples (oreilles, coudes).",
        "confirmation_methods": "Sérologie (chien) ; réponse au traitement ; raclages répétés.",
    },
]
