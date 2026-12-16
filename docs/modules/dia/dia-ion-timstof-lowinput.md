# LFQ, precursor ion (timsTOF, low input)

{bdg-success}`alpha` {bdg-primary-line}`Quantification` — DIA, timsTOF Ultra 2, low input (200 pg)

```{admonition} This module is in alpha stage
:class: warning
This module is still in active development. Its scope, metrics, or dataset may change as we refine
it based on community feedback. Submissions are welcome, but please be aware that comparisons may
shift in future versions.
```

Compares the sensitivity and quantification accuracy of workflows for data-independent acquisition
(DIA) data acquired in dia-PASEF mode on a timsTOF Ultra 2 (Bruker), on low-input samples of
approximately 200 pg protein amount.

For the equivalent low-input dataset on an Orbitrap Astral, see
[LFQ, precursor ion (Astral, low input)](dia-ion-astral-lowinput.md); for bulk dia-PASEF data on a
timsTOF SCP, see [LFQ, precursor ion (diaPASEF)](dia-ion-diapasef.md).

```{button-link} https://proteobench.cubimed.rub.de/Quant_LFQ_DIA_ion_timsTOF_lowinput
:color: primary
:class: sd-px-4

Open in web app
```

## At a glance

| | |
|---|---|
| Acquisition | DIA (dia-PASEF) |
| Instrument | timsTOF Ultra 2, low input (~200 pg) |
| Level | Precursor ion (modified sequence + charge) |
| Metric | Epsilon (quantification accuracy) |

## What this module tests

This module is best suited to evaluate the impact of, among others:

- search engine identification
- peak picking
- low-level ion signal normalization

It is **not** designed to evaluate later-stage post-processing of quantitative data (e.g. missing
value replacement or manual filtering); please upload data without that kind of post-processing.
Other modules focus specifically on those steps.

## Dataset

A [timsTOF dataset with low-input three-proteome mixture samples](https://www.biorxiv.org/content/10.64898/2026.07.13.738155v1.full.pdf),
with two distinct abundance ratios of tryptic digest, each injected at a total of 200 pg protein
amount. This corresponds to logarithmic fold changes (log2FC) of 0, −2, and 1 for human, *E. coli*,
and yeast respectively. The human proportion was sourced from Pierce™ HeLa Protein Digest Standard
(Thermo Fisher Scientific, #88328).

Chromatographic separation was carried out on a Vanquish Neo UHPLC system (Thermo
Fisher Scientific) using a two-column setup: a PepMap C18 trapping column
(5 mm × 300 μm, Thermo Fisher Scientific) for online desalting, coupled to an Ionopticks
Aurora Series C18 analytical column (8 cm × 75 μm).
The chromatographic gradient was initiated at 4% B (20% H2O, 79.9% acetonitrile, 0.1%
FA) and a flow rate of 800 nL, ramped to 12% B within 0.075 min, followed by 18% within
0.188 min, 35% in 0.8 min and 99% within 0.05 min. Held at 99% for 0.338 min, flow rate
was decreased to 100 nL and held for 6.249 min afterwards increased to 800 nL and 4%
B in 0.05 min.

Acquisition on the timsTOF Ultra2 was performed in diaPASEF mode accumulating a
ramping from 0.7-1.3 1/K0 in 100 ms with High Sensitivity Mode enabled and a collision
energy slope of 0.6-1.6 starting for the IM range of 20-59. DIA PASEF windows were
dynamically placed from 400-1000 m/z as follows:

| Cycle Id | Start IM [1/K0] | End IM [1/K0] | Start Mass [m/z] | End Mass [m/z] |
|----------|-----------------|---------------|-------------------|-----------------|
| 1        | 0.97            | 1.45          | 722.28            | 767.38          |
| 1        | 0.84            | 0.97          | 557.33            | 587.32          |
| 1        | 0.64            | 0.84          | 400               | 434.58          |
| 2        | 0.99            | 1.45          | 766.38            | 818.9           |
| 2        | 0.89            | 0.99          | 586.32            | 617.81          |
| 2        | 0.64            | 0.89          | 433.58            | 470.59          |
| 3        | 1.01            | 1.45          | 817.9             | 882.96          |
| 3        | 0.905           | 1.01          | 616.81            | 650.32          |
| 3        | 0.64            | 0.905         | 469.59            | 501.26          |
| 4        | 1.045           | 1.45          | 881.96            | 956.47          |
| 4        | 0.925           | 1.045         | 649.32            | 684.39          |
| 4        | 0.64            | 0.925         | 500.26            | 529.81          |
| 5        | 1.11            | 1.45          | 955.47            | 1000            |
| 5        | 0.955           | 1.11          | 683.39            | 723.28          |
| 5        | 0.64            | 0.955         | 528.81            | 558.33          |

```{note}
Raw files are not yet on ProteomeXchange; the reserved identifier is PXD080610.
```

**Download:**
- [All raw files + FASTA (single archive)](https://proteobench.cubimed.rub.de/raws/DIA-timstof-lowinput/all_data_LFQ_Quant_DIA_timstof_lowinput.tar.gz)
- Individual `.d` folders from the [ProteoBench server](https://proteobench.cubimed.rub.de/raws/DIA-timstof-lowinput/)
- [FASTA (HYE mixed species + contaminants)](https://proteobench.cubimed.rub.de/fasta/ProteoBenchFASTA_MixedSpecies_HYE.zip),
  contaminants from [Frankenfield et al., JPR](https://pubs.acs.org/doi/10.1021/acs.jproteome.2c00145)

```{important}
Do not rename the downloaded raw files.
```

## How the metric is calculated

For each precursor ion, ProteoBench sums the signal per raw file, removes contaminants (flagged
`Cont_` in the FASTA) and precursors matching multiple species, log2-transforms the remaining
values, then computes the mean and coefficient of variation (CV) per condition. The difference
between the mean log2 intensity in A and B is compared against the expected log2 fold change for
that precursor's species — that difference is **epsilon**.

The main plot shows the number of unique precursor ions quantified (vertical axis) against the
mean or median absolute epsilon (horizontal axis).

## Run your workflow

Run your analysis on the downloaded files, then follow
[Your First Submission](../../your-first-submission/index.md) to upload, inspect, and (if you'd
like) submit your results publicly.

## Tool-specific setup

**Table: input files required for metric calculation and public submission**

| Tool | Input file | Parameter file |
|---|---|---|
| AlphaDIA | `precursors.parquet/.tsv (v2+) or precursor.matrix.tsv + precursors.tsv (v1)` | `log_alphadia.txt` |
| MuMDIA | `precursors.tsv` | `experiment_manifest.json` |
| Custom | `custom_input.tsv` | — |
| DIA-NN | `report.tsv or report.parquet` | `report.log.txt` |
| FragPipe | `combined_precursor.tsv` | `fragpipe.workflow` |
| FragPipe (DIA-NN quant) | `report.tsv or report.parquet` | `fragpipe.workflow` |
| MSAID | `MSAID_output.tsv` | `MSAID_params.csv` |
| MaxQuant | `evidence.txt` | `mqpar.xml` |
| PEAKS | `lfq-features.csv` | `*.txt` |
| Spectronaut | `*.tsv` | `ExperimentSetupOverview.txt` |

Expand a tool below for setup details.

:::{dropdown} DIA-NN
1. Import `.d` files.
2. Add the FASTA, but do not select "Contaminants" (already included).
3. Turn on FASTA digest for library-free search / library generation.
4. Do not set verbosity/log level above 1, or parameter parsing will fail.
5. Upload `*_report.tsv` or `*_report.parquet` for scoring and `report.log.txt` for public
   submission.
:::

:::{dropdown} AlphaDIA
1. Select the FASTA and import `.d` files in "Input files".
2. Define search parameters in "Method settings".
3. Turn on "Predict Library".
4. Turn on "Precursor Level LFQ".
5. Required output files depend on version: AlphaDIA v1.x needs both `precursors.tsv` and
   `precursor.matrix.tsv` (or use the
   [conversion notebook](https://github.com/Proteobench/ProteoBench/blob/main/jupyter_notebooks/submission/ProteoBench_input_conversion.ipynb));
   later versions need only `precursors.parquet`/`.tsv`.
:::

:::{dropdown} FragPipe
In FragPipe 25, FragDIA is the default DIA quantification engine and DIA-NN is no longer bundled.

1. Load the built-in DIA-PredLib workflow. FragCast predicts a spectral library from the whole
   FASTA, and FragDIA searches and quantifies the runs with two-pass library refinement.
2. After importing `.d` files, assign experiments "by File Name".
3. **Do not add contaminants when adding decoys to the database.**
4. Upload `combined_precursor.tsv` from the `dia-quant-output` folder for scoring, and the
   `fragpipe.workflow` file that FragPipe saves in the results folder for public submission.

To predict the library with transfer learning instead, load the built-in DIA-TL-PredLib_Phospho
workflow and remove phosphorylation from it: uncheck the STY +79.96633 variable modification in
MSFragger, clear "Target modifications" in FragDIA, turn off PTMProphet, and check "Mass defect
filter" in diaTracer (on in DIA-PredLib; the phospho workflow turns it off). Then set three more
settings as in DIA-PredLib: the precursor m/z range of the predicted library to 300–1800,
"Write calibrated mzML" in MSFragger unchecked, and `--minPepLen 8` in "Cmd line opts" under
"FDR filter and report" in the Validation tab.

ProteoBench reads `Peptide Sequence`, `Modified Sequence`, `Charge`, `Protein` — concatenated with
`Mapped Proteins` — and the `<run> Intensity` columns of `combined_precursor.tsv`. The file must
have the `Global Precursor Q Value` column, which only FragDIA writes, so IonQuant's
`combined_ion.tsv` is not accepted; for a FragPipe run quantified by DIA-NN, select "FragPipe (DIA-NN
quant)". Rows whose `Is Decoy` is true (FragDIA writes decoys only with
"Include decoys in reports" checked) or whose `Protein` starts with `rev_` are removed as decoys.

FragDIA writes modifications as UniMod accessions (e.g. `C(UniMod:4)`); ProteoBench rewrites them
into the delta masses IonQuant writes (`C[57.0215]`), so a peptidoform gets the same precursor ion
as in the FragPipe results of the DDA ion modules. Acetyl, carbamidomethyl and oxidation are named
in the precursor ions (`[Acetyl]-`, `C[Carbamidomethyl]`, `M[Oxidation]`). Pyro-Glu is not named:
as in the DDA ion modules, its precursor ions carry the delta mass (`[-17.0265]-Q`,
`[-18.0106]-E`). Any other UniMod accession is kept, written in lower case (e.g. `[unimod:21]`).
:::

:::{dropdown} FragPipe (DIA-NN quant)
1. Load the DIA_SpecLib_Quant workflow (DIA-EmpLib in FragPipe 25).
2. After importing `.d` files, assign experiments "by File Name".
3. **Do not add contaminants when adding decoys to the database.**
4. Upload `*report.tsv` for scoring and `fragpipe.workflow` for public submission.

FragPipe 25 does not bundle DIA-NN: to quantify with DIA-NN, select a separately installed DIA-NN
executable in FragPipe and run DIA-NN instead of FragDIA. The report is written to the
`dia-quant-output` folder.

FragPipe reports protein identifiers across two columns ("Proteins" and "Mapped Proteins"); these
are concatenated to form the protein groups.
:::

:::{dropdown} Spectronaut
Accepted format: BGS Factory Report — `..._Report.tsv` for scoring,
`..._Report.setup.txt` for parameter parsing.

1. Import the module FASTA in "Databases" (UniProt parsing rule).
2. In "Analysis", select "Set up a DirectDIA Analysis from folder" and load the raw-file folder.
3. Select the FASTA as the database.
4. Choose search settings.
5. Assign conditions: `..._Condition_A_REP1`–`REP3` to "A", `..._Condition_B_REP1`–`REP3` to "B".
6. Skip GO terms/library extensions.
7. Run the search, then export a BGS Factory Report as `..._Report.tsv`.
8. Upload `..._Report.tsv` privately and `..._Report.setup.txt` for public submission.
:::

:::{dropdown} MaxDIA (work in progress)
By default MaxDIA uses its own contaminants-only FASTA. This module's FASTA already includes a
curated contaminant set, so **untick "Include contaminants"** (Global parameters → Sequences), and
set FASTA parsing to `Identifier rule = >([^\t]*)`, `Description rule = >(.*)`. Use "No Fractions"
and name experiments `A_REP1`–`A_REP3`, `B_REP1`–`B_REP3`.

Upload `evidence.txt` for scoring and `mqpar.xml` for public submission.
:::

:::{dropdown} PEAKS
Rename samples (Sample 1→6) to match the raw file names exactly:
`LFQ_Astral_DIA_15min_50ng_Condition_A_REP1`–`REP3`, `..._Condition_B_REP1`–`REP3`.

ProteoBench automatically corrects small naming differences (case, spacing, minor typos) in PEAKS
sample names, but anything it can't confidently resolve will still fail with a message telling you
which name(s) didn't match. Exact names are still the safest bet.

Set Enzyme = trypsin, Instrument = timsTOF, Fragment = CID, Acquisition = DIA. In the workflow, use
the Quantification option; define search parameters in "DB search". In "Quantification" use "Label
Free" (individually or grouped by condition); in "Report" set both Precursor/Peptide FDR and
Protein Group FDR to 1%. Check "All Search Parameters" and the "Feature Vector CSV" (Export tab)
once finished.
:::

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
  `LFQ_Astral_DIA_15min_50ng_Condition_A_REP1` … `LFQ_Astral_DIA_15min_50ng_Condition_B_REP3`

The table must not contain non-validated ions.
:::

### How ProteoBench maps each tool's columns

Each tool's output format is described in a `.toml` file under
`proteobench/io/parsing/io_parse_settings/`, defining `[mapper]` (column-name mapping),
`[condition_mapper]`/`[run_mapper]` (raw file to condition/sample), `[species_mapper]` (protein-ID
suffix to species), `[general]` (contaminant flag `Cont_` and decoy flag), and
`[modifications_parser]` where needed.

## Result columns

After upload, the results table includes: the precursor ion (modified sequence + charge); mean and
standard deviation of log2-transformed and of raw intensity per condition; CV per condition; the
difference of mean log2 values between conditions; per-raw-file intensity; the number of raw files
with a non-missing value; species and whether the sequence is species-specific; the expected ratio
for that species; and epsilon.

Use the slider to set the minimum number of raw files a precursor must be quantified in to be
included in the plot.

## Parameters tracked for public submission

Upload your parameter file under "Download calculated ratios"; see
[Tool-specific setup](#tool-specific-setup) above for which file that is per tool. ProteoBench
tracks:

- software tool name and version; search engine name and version, if different
- FDR threshold (PSM, precursor, peptide, protein level)
- match-between-runs (on/off)
- precursor and fragment m/z range and mass tolerance
- enzyme (Trypsin, for this dataset) and maximum missed cleavages
- minimum/maximum peptide length
- fixed and variable modifications, and the maximum number of modifications
- minimum/maximum precursor charge

If any of these are missing from your parameter file, add them in the `Comments for submission`
field.

```{admonition} Check your parameter file for personal information
:class: warning
Parameter files can embed local file paths (FASTA location, raw data location, tool installation
paths) that may reveal personal or institutional information. Review and sanitize before
submission.
```

Once submitted you'll get a pull-request link; save it to track your submission (see
[what happens next](../../your-first-submission/index.md#6-submit-for-public-review)).
[Contact us](mailto:proteobench@eubic-ms.org?subject=ProteoBench_query) or
[open an issue](https://github.com/Proteobench/ProteoBench/issues/new) with any problems.
