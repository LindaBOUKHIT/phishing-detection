# Sources et droits — dataset enrichi C1 v1 (TICKET-53)

Vérification documentaire : 7 décembre 2026. **Ne pas publier le dataset sur S3 ou GitHub tant que les
vérifications de provenance restantes ne sont pas terminées.** Une empreinte SHA-256 garantit
l'identité des octets, pas les droits de redistribution. Ne pas ouvrir les URL du corpus.

## PhiUSIIL (source C1 initiale)

- Arvind Prasad et Shalini Chandra, *PhiUSIIL Phishing URL Dataset*, UCI, DOI
  https://doi.org/10.1016/j.cose.2023.103545 ; fiche https://archive.ics.uci.edu/dataset/967/phiusiil+phishing+url+dataset.
- Licence annoncée par UCI : CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/).
- Fichier `PhiUSIIL_Phishing_URL_Dataset.csv` ; conserver le brut C1 et son empreinte.
- Transformation : sélection URL/label, dédoublonnage, exclusion des contradictions multisources,
  partitionnement groupé.

## LegitPhish v2

- Rachana Potpelwar, Uday Kulkarni, Jaishri Waghmare, *LegitPhish Dataset*, version 2,
  22 mai 2025, Mendeley Data, DOI https://doi.org/10.17632/hx4m73v2sf.2.
- Fiche officielle et licence CC BY 4.0 : https://data.mendeley.com/datasets/hx4m73v2sf/2.
- Fichier local `external/url_features_extracted1.csv` ; conserver seulement URL et ClassLabel,
  renommer ClassLabel en label, nettoyer, dédoublonner, échantillonner par classe.
- Attribution obligatoire, lien vers la licence, indication des modifications. Vérifier que le
  fichier local est bien celui de la version 2 ; aucune garantie de droits sur les pages elles-mêmes.

## OWS

- Mohammed Al-Maamari, Mahmoud Istaiti, Saber Zerhoudi, Michael Dinzinger, Michael Granitzer,
  Jelena Mitrovic, *A Comprehensive Dataset for Webpage Classification*, 2024.
- Dépôt utilisé : https://doi.org/10.5281/zenodo.10795435 (Part 2).
- Part 1, version 1 : https://doi.org/10.5281/zenodo.10775260 ; dépôt avec licence CC BY 4.0
  affichée à https://doi.org/10.5281/zenodo.10775259.
- Les deux fiches annoncent `OWS_URL_DS.csv` avec le même MD5
  `9464c466a5b3aa20b9dc7fe4edb3643d`. MD5 du fichier local confirmé (voir vérifications complémentaires).
  Le SHA-256 local est fixé dans `rebuild_v1.py`. Le MD5 local correspond à celui annoncé pour la version CC BY 4.0.
- Citation complémentaire demandée : Granitzer et al., *Impact and development of an Open Web Index
  for open web search*, 2023, https://doi.org/10.1002/asi.24818.
- Transformation : retenir Benign (1) et Malicious/Phishing (0) seulement, écarter les autres
  catégories, nettoyer, dédoublonner et échantillonner. Aucun HTML redistribué.

## ISCX-URL2016 — provenance à confirmer

- Canadian Institute for Cybersecurity, University of New Brunswick, *URL dataset (ISCX-URL2016)*,
  https://www.unb.ca/cic/datasets/url-2016.html.
- Conditions officielles : https://www.unb.ca/cic/datasets/ autorise la redistribution sous réserve
  de citer le dataset et l'article associé.
- Article : Mohammad Saiful Islam Mamun, Mohammad Ahmad Rathore, Arash Habibi Lashkari,
  Natalia Stakhanova et Ali A. Ghorbani, *Detecting Malicious URLs Using Lexical Analysis*,
  Network and System Security, Springer, 2016, p. 467–482.
- Le fichier local `external/iscx_benign.csv` provient du miroir GitHub :
  https://github.com/shreyagopal/Phishing-Website-Detection-by-Machine-Learning-Techniques/blob/master/DataFiles/1.Benign_list_big_final.csv.
- **Vérification non terminée** : télécharger le fichier bénin du dépôt officiel via le lien
  de la fiche UNB, comparer les SHA-256. Si les octets diffèrent, comparer les lignes URL et
  leur ordre, expliquer toute différence et confirmer les droits sur la copie utilisée.
  Ne pas remplacer silencieusement le fichier local : cela modifierait la reconstruction.
- Transformation : 35 378 URL bénignes, label 1, nettoyage et partitionnement groupé.
- Ne pas confondre avec `iscx_compphish.csv`, exclu de la sélection finale.

## Publication

Les fichiers de données ne doivent pas être versionnés dans Git. Conserver les liens sources,
les citations, les transformations et les empreintes avec l'artefact S3. Ne pas attribuer une
licence unique à l'ensemble composite tant que les droits de chaque composant ne sont pas établis.
Le drapeau CLI `--confirm-redistribution` matérialise une confirmation humaine préalable ;
il ne constitue pas un contrôle juridique automatique. Restreindre l'accès au bucket de travail.

## Résultats des vérifications complémentaires

- OWS : MD5 local identique au MD5 publié sur Zenodo :
  9464c466a5b3aa20b9dc7fe4edb3643d.

- ISCX : comparaison avec un deuxième miroir GitHub :
  https://github.com/matf-ml/ml19-classifying-spam-urls

- SHA-256 identique pour les deux miroirs :
  07cd35b469ad2c1cbe8c4a56c59e76560b6253978e8e625e90286ff0f6bc18b2.

- La comparaison avec le fichier original UNB reste non
  réalisée, car son téléchargement nécessite un formulaire.

- Reconstruction du dataset : 377088 lignes, contenu et
  partitions strictement identiques à la référence EDA.

## Révision v1.1.0 — filtrage de confidentialité

Transformation supplémentaire commune aux quatre sources : retrait de 3 271 URL
par le module `data/privacy.py`, après le partitionnement historique. Le corpus
filtré contient 373 817 URL ; ISCX passe de 35 378 à 35 182 URL. Aucun changement
sur les autres lignes. Zéro détection résiduelle selon les 11 contrôles, sans
certification d'anonymisation. Les attributions et conditions des sources restent
applicables. La correspondance avec le fichier officiel UNB n'est pas établie.
La distribution reste conditionnée à la vérification des droits et des risques
résiduels de confidentialité ; ne pas diffuser le corpus historique ni l'audit brut.
