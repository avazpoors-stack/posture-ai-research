# Intended Use — Research Version 0.1

## Product
Posture AI is a research tool for image-quality assessment, extraction of explicitly labelled geometric posture-measurement proxies from protocolled photographs, and longitudinal research tracking.

## Intended users
Trained physiotherapists and clinical researchers. It is not intended for unsupervised patient use.

## Intended population and setting
Adults aged 18–60 who can stand independently, in a controlled indoor capture environment and using the project capture protocol.

## Permitted outputs
- image-quality status and retake reasons;
- landmark visibility status;
- geometric measurement proxies;
- postural alignment/asymmetry indicators requiring professional review;
- longitudinal comparison of measurements collected with the same protocol.

## Not intended for
- medical diagnosis of scoliosis, kyphosis, lordosis, or any disease;
- Cobb-angle or radiographic-angle estimation;
- treatment recommendation, emergency triage, or replacement of a clinical examination/radiography;
- use with images that fail the capture-quality gate.

## Research reference standard
The current research phase uses independent annotations by two qualified physiotherapists and protocol-defined manual measurements where applicable. These annotations are research labels, not diagnostic ground truth.

## Core limitations
MediaPipe landmarks are not anatomical vertebral landmarks. In particular, a shoulder landmark is not C7; any ear-to-shoulder angle is a geometric proxy, not a standard craniovertebral angle.
