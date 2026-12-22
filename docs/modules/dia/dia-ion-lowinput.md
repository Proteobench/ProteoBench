# LFQ, low input

{bdg-dark}`archived` {bdg-primary-line}`Quantification` — DIA, Orbitrap Astral, low sample input

```{admonition} This module is archived
:class: warning
Superseded by the [LFQ, precursor ion (Astral, low input)](dia-ion-astral-lowinput.md) and
[LFQ, precursor ion (timsTOF, low input)](dia-ion-timstof-lowinput.md) modules, following
[this discussion](https://github.com/orgs/Proteobench/discussions/426). Existing public results
remain viewable, and you can still benchmark your own results privately against them, but the
module no longer accepts public submissions. For new low-input benchmarking, use one of the
modules above instead.
```

Compares the sensitivity and quantification accuracy of workflows for data acquired with
data-independent acquisition (DIA) on an Astral at low sample input (single-cell-scale amounts).

For bulk sample analyses on the same instrument type, see [LFQ, precursor ion (Astral)](dia-ion-astral.md).

```{button-link} https://proteobench.cubimed.rub.de/Quant_LFQ_DIA_ion_lowinput
:color: primary
:class: sd-px-4

Open in web app
```

## At a glance

| | |
|---|---|
| Acquisition | DIA |
| Instrument | Orbitrap Astral, low input |
| Level | Precursor ion |
| Metric | Epsilon (quantification accuracy) |

## What this module tests

Search-specific instructions, metric definitions, and result-column descriptions are shared with
the bulk [DIA Astral module](dia-ion-astral.md); see that page for the full detail. This module is
**not** designed to evaluate later-stage post-processing (e.g. missing value replacement or manual
filtering).

## Dataset

A subset of the Astral DIA data described in
[Bubis et al., 2024](https://www.biorxiv.org/content/10.1101/2024.02.01.578358v2.abstract), using
only the series with 240:10 (condition "A") and 200:50 (condition "B") ratios, three replicates
each. Samples are a mixture of HeLa (Thermo Scientific, Pierce™ HeLa Protein Digest Standard,
88328) and yeast (Promega, MS Compatible Yeast Protein Extract Digest, *S. cerevisiae*, V7461),
combined in 0.1% TFA.

**Download:**
- [All raw files + FASTA (single archive)](https://proteobench.cubimed.rub.de/raws/DIA-SingleCell/all_data_LFQ_Quant_DIA_SC.tar.gz)
- Or from [ProteomeXchange PXD049412](https://www.ebi.ac.uk/pride/archive/projects/PXD049412):
  `20231123_DIA_240k_20Th_40ms_FAIMSCV-48_gas3p8_240pg_10pg_H_Y_r1`–`r3` (condition A) and
  `..._200pg_50pg_H_Y_r1`–`r3` (condition B)
- [FASTA (HY mixed species + contaminants)](https://proteobench.cubimed.rub.de/fasta/ProteoBenchFASTA_MixedSpecies_HY.zip),
  contaminants from [Frankenfield et al., JPR](https://pubs.acs.org/doi/10.1021/acs.jproteome.2c00145)

```{important}
Do not rename the downloaded raw files.
```

## Run your workflow

Run your analysis on the downloaded files, then follow
[Your First Submission](../../your-first-submission/index.md) to upload and inspect your results
privately. This archived module does not accept public submissions.

## Tool-specific setup

**Table: input files required for metric calculation and public submission**

| Tool | Input file | Parameter file |
|---|---|---|
| AlphaDIA | `precursors.parquet/.tsv (v2+) or precursor.matrix.tsv + precursors.tsv (v1)` | `log_alphadia.txt` |
| Custom | `custom_input.tsv` | — |
| DIA-NN | `report.tsv or report.parquet` | `report.log.txt` |
| FragPipe | `combined_precursor.tsv` | `fragpipe.workflow` |
| FragPipe (DIA-NN quant) | `report.tsv or report.parquet` | `fragpipe.workflow` |
| MSAID | `MSAID_output.tsv` | `MSAID_params.csv` |
| MaxQuant | `evidence.txt` | `mqpar.xml` |
| MuMDIA | `precursors.tsv` | `experiment_manifest.json` |
| PEAKS | `lfq.features.csv` | `*.txt` |
| Spectronaut | `*.tsv` | `ExperimentSetupOverview.txt` |

For per-tool setup steps, see the [DIA Astral bulk module's tool-specific setup](dia-ion-astral.md#tool-specific-setup) — the same tools and general workflow apply here.

:::{dropdown} MuMDIA
1. Search all runs of the module together, in one `mumdia run` with every file (or
   `mumdia run-experiment`), so that the experiment-wide report tables are written.
2. Upload `precursors.tsv` from the output folder for scoring. ProteoBench reads the
   `recipe_<run>` columns, the quantity of MuMDIA's default quantification recipe (MuMDIA versions after 0.17.0;
   it is absent from older tables). For a table without them it reads `normalised_<run>` (one factor per run), and
   `quantity_<run>` when that is absent too.
3. Upload `experiment_manifest.json` from the same folder for public submission. It holds the
   engine version and the resolved configuration.
4. A search on an imported spectral library does not digest a FASTA, so the enzyme, peptide
   lengths, modifications and charge range of the library are not in the manifest: fill them in on
   the submission form.
:::

:::{dropdown} Custom format
If your tool isn't listed above, upload a tab-delimited table with:

- `Sequence` — unmodified peptide sequence
- `Proteins` — `;`-separated identifiers, including the species flag (e.g. `_YEAST`)
- `Charge` — precursor charge
- `Modified sequence` — sequence with localized modifications, in
  [ProForma](https://www.psidev.info/proforma)
- one quantitative column per sample:
  `20231123_DIA_240k_20Th_40ms_FAIMSCV-48_gas3p8_240pg_10pg_H_Y_r1`–`r3` (condition A),
  `..._200pg_50pg_H_Y_r1`–`r3` (condition B)

The table must not contain non-validated ions.
:::

## Parameters tracked for public submission

Parameters tracked, result columns, and how the metric is calculated are the same as the
[DIA Astral bulk module](dia-ion-astral.md); see that page for the full list.

[Contact us](mailto:proteobench@eubic-ms.org?subject=ProteoBench_query) or
[open an issue](https://github.com/Proteobench/ProteoBench/issues/new) with any problems.
