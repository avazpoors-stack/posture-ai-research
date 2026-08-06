# Terminology and Naming Policy

## User-facing prohibited claims
Do not use: **diagnosis**, **diagnose**, **clinical diagnosis**, **CVA**, **Cobb angle**, **scoliosis detection**, **kyphosis measurement**, **lordosis measurement**, or **medical-grade** unless the text explicitly says the claim is unavailable/not performed.

## Approved research terminology
| Avoid | Use instead |
|---|---|
| DiagnosisResult | ScreeningAssessment |
| diagnose() | assess_screening() |
| ClinicalRulesEngine | ScreeningRulesEngine |
| cervical_angle / CVA | ear_to_shoulder_sagittal_angle_proxy_deg |
| thoracic_angle | upper_trunk_flexion_proxy_deg |
| lumbar_angle | hip_to_knee_alignment_proxy_deg |
| scoliosis | frontal_trunk_asymmetry_indicator |
| kyphosis | upper_trunk_flexion_indicator |
| lordosis | sagittal_pelvic_alignment_indicator (only after registry approval) |
| Normal/Mild/Warning/Severe | within_configured_reference / minor_deviation / attention / high_attention / not_assessable |

## Rule
Every measurement must disclose whether it is a validated anatomical measurement or a geometric proxy. Until a feature has a documented validation claim, it is a **proxy**.
