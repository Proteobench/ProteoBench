# LFQ, peptidoform (QExactive)

{bdg-info}`beta` {bdg-primary-line}`Quantification` — DDA, Q Exactive HF-X Orbitrap, peptidoform level

```{admonition} This module is in beta stage
:class: note
This module has been validated and is suitable for submissions. However, metrics or thresholds may
be refined as we gather more community results and feedback.
```

Compares label-free quantification (LFQ) accuracy and sensitivity for workflows run on the same
data-dependent acquisition (DDA) dataset as [LFQ, precursor ion (QExactive)](dda-ion-qexactive.md),
but scored at the **peptidoform level** (summarized from precursor-ion quantities) rather than the
precursor-ion level.

```{button-link} https://proteobench.cubimed.rub.de/Quant_LFQ_DDA_peptidoform
:color: primary
:class: sd-px-4

Open in web app
```

## At a glance

| | |
|---|---|
| Acquisition | DDA |
| Instrument | Q Exactive HF-X Orbitrap |
| Level | Peptidoform |
| Metric | Epsilon (quantification accuracy) |

## What this module tests

The dataset and metric definitions are identical to the
[precursor-ion-level module](dda-ion-qexactive.md); the only difference is that quantities are
summarized to the peptidoform level before scoring. See that page for the full description of the
dataset, sample composition, and how epsilon is calculated.

## Run your workflow

Run your analysis on the [same dataset](dda-ion-qexactive.md#dataset), then follow
[Your First Submission](../../your-first-submission/index.md) to upload, inspect, and submit
your results. The [web app](https://proteobench.cubimed.rub.de/Quant_LFQ_DDA_peptidoform) is where
you upload results and submit them for public review.

## Tool-specific setup

**Table: input files required for metric calculation and public submission**

| Tool | Input file | Parameter file |
|---|---|---|
| Custom | `custom_input.tsv` | — |
| FragPipe | `combined_modified_peptide.tsv` | `fragpipe.workflow` |
| PEAKS | `lfq.features.csv` | `*.txt` |
| WOMBAT | `*.csv` | `config.yaml` |

```{note}
Tool-specific setup instructions for this module are still being written. In the meantime, the
[precursor-ion-level module's tool-specific setup](dda-ion-qexactive.md#tool-specific-setup) covers
the same tools and input conventions for the QExactive DDA dataset.
```

:::{dropdown} FragPipe
1. Select the LFQ-MBR workflow (single enzyme only).
2. After importing raw files, assign experiments "by File Name".
3. **Do not add contaminants when adding decoys to the database.**
4. Upload `combined_modified_peptide.tsv` for scoring, and `fragpipe.workflow` as the parameter
   file. Both are in the FragPipe results folder.

ProteoBench reads `Peptide Sequence`, `Modified Sequence`, `Protein` — concatenated with
`Mapped Proteins` — and the `<run> Intensity` columns from `combined_modified_peptide.tsv`. IonQuant
computes this intensity per run as the sum of the `combined_ion.tsv` intensities of the peptidoform's
most intense charge states (at most three). The `<run> MaxLFQ Intensity` columns are not used.
Rows whose `Protein` starts with `rev_` are removed as decoys (`Mapped Proteins` is not checked, so
a target peptide that also maps to a decoy entry is kept); with "Print decoys" unchecked under "FDR
filter and report" in the Validation tab (the default), the file holds none. Pyro-Glu is named in
the peptidoforms (`[Gln->pyro-Glu]-Q`, `[Glu->pyro-Glu]-E`), as are acetyl, carbamidomethyl and
oxidation.
:::

For WOMBAT, rows where FlashLFQ joined several peptides with `|` (for example `PEPAK|PEPBK`) are
removed before scoring, because they do not correspond to one peptidoform.

## Parameters tracked for public submission

Upload your parameter file alongside your results. See
[Your First Submission](../../your-first-submission/index.md#5-fill-in-the-metadata) for the
general submission and metadata process, and the
[precursor-ion-level module](dda-ion-qexactive.md#parameters-tracked-for-public-submission) for the
full list of parameters ProteoBench tracks for this dataset.

[Contact us](mailto:proteobench@eubic-ms.org?subject=ProteoBench_query) or
[open an issue](https://github.com/Proteobench/ProteoBench/issues/new) with any problems.
