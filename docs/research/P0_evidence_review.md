# P0 Evidence Review — Why the initial safety changes are required

**Research date:** 2026-08-06  
**Scope:** terminology, proxy naming, independent annotations, missing-data handling, view restrictions, and EU privacy/regulatory context.

## Findings used for P0

1. **Photogrammetric forward-head measures require anatomically meaningful landmarks and a standardised protocol.** A systematic review found favourable reliability for photogrammetry but noted that validity evidence is limited and that CVA measurement depends on accurately locating C7 and the tragus. Therefore, an angle made from MediaPipe ear and shoulder landmarks must be named an ear-to-shoulder geometric proxy, not CVA.
   - Mylonas et al. (2022), *Reliability and Validity of Non-radiographic Methods of Forward Head Posture Measurement: A Systematic Review*: https://pmc.ncbi.nlm.nih.gov/articles/PMC9354067/

2. **2D photographs can support posture screening/monitoring, but they are not interchangeable with radiographic scoliosis measurement.** The cited scoliosis study identifies useful photogrammetric postural indices while retaining standing radiographs as the reference standard for deformity severity. Hence the app must output asymmetry indicators, not scoliosis diagnoses or Cobb angles.
   - Zhang et al. (2023), *Scientific Reports*: https://www.nature.com/articles/s41598-023-41267-2

3. **Camera geometry and measurement method must be standardised.** A posture-photogrammetry review specifically recommends uniform camera height, participant–camera distance, and measurement methods when generating normative posture data.
   - Ruivo et al. / literature review indexed at PubMed: https://pubmed.ncbi.nlm.nih.gov/28559753/

4. **Medical-purpose claims can qualify software as medical device software in the EU.** MDCG guidance states that a software product with a medical purpose of its own may qualify as MDSW; intended purpose is decisive. Avoiding unsupported diagnostic claims is therefore a P0 product-safety control, not only wording.
   - European Commission, MDCG 2019-11 Rev.1: https://health.ec.europa.eu/document/download/b45335c5-1679-4c71-a91c-fc7a4d37f12b_en

5. **Health-related information is specially protected under GDPR.** Article 9 provides additional protection for data concerning health. Deployment in the EU requires a documented legal basis and an Article 9 condition, plus appropriate safeguards; this repository is not legal advice.
   - GDPR Article 9 overview/text: https://gdprhub.eu/Article_9_GDPR

6. **Model development must preserve missingness and use independent data.** GMLP principles call for representative data, independent training/test data, valid reference data and controls against degradation. Turning missing measurement data into a numerical zero hides a clinically/analytically relevant failure mode.
   - Good Machine Learning Practice principles: https://www.healthcareproducts.org/wp-content/uploads/2022/11/930-Forrest-FDA-GMLP-for-the-TPLC_Final.pdf

## P0 implementation decisions
- No diagnosis language in the public domain model.
- Expert labels are append-only annotation records and are independent of generated datasets.
- Missing required feature or unsupported view returns `not_assessable`.
- `sample_id` is SHA-256 of original image bytes; derived datasets are replaceable.
- P1 will define the capture protocol and a feature registry before any new assessment feature is enabled.
