# Parameters parsed for public submission

ProteoBench automatically retrieves the parameters used for a workflow run from the parameter file
submitted alongside the results. Parsing depends on the tool, and is described below. If you have
suggestions or concerns about how a parameter is parsed, please
[open a GitHub issue](https://github.com/Proteobench/ProteoBench/issues).

```{admonition} Check your parameter file for personal information
:class: warning
Parameter files can embed file paths (FASTA location, raw data location, tool installation paths)
that may reveal a personal username or institutional directory structure. Review and sanitize
paths before submission.
```

A single-table overview of the parsing methodology for all supported tools is generated from this
page and available as
[`parsing_overview.tsv`](https://github.com/Proteobench/ProteoBench/tree/main/docs/parsing_overview.tsv).

## General comments on the parameters retrieved by ProteoBench

The parameters retrieved from parameter files for the **quantification (LFQ) modules** are:

| Parameter | Description |
|---|---|
| software_name | Name of the software tool. |
| software_version | Version of the software tool used to generate the run. |
| search_engine | Name of the search engine used for MS-based identification. Often the same as the software name, but relevant for workflows that allow multiple search engines (e.g. quantms). |
| search_engine_version | Version of the search engine. |
| ident_fdr_psm | Target or obtained FDR at PSM level. |
| ident_fdr_peptide | Target or obtained FDR at peptide level. |
| ident_fdr_protein | Target or obtained FDR at protein level. |
| enable_match_between_runs | TRUE if match between runs is enabled. |
| precursor_mass_tolerance | Precursor mass tolerance used for identification (format: `[-20 ppm, 20 ppm]`). |
| fragment_mass_tolerance | Fragment mass tolerance used for identification (format: `[-50 ppm, 50 ppm]`). |
| enzyme | Enzyme used for digesting peptides. |
| semi_enzymatic | TRUE if semi-specific (not fully enzymatic) digestion is allowed. |
| allowed_miscleavages | Maximum missed cleavages allowed per peptide. |
| min_peptide_length | Minimum peptide length considered. |
| max_peptide_length | Maximum peptide length considered. |
| fixed_mods | Fixed modifications (PTMs) considered. |
| variable_mods | Variable modifications (PTMs) considered. |
| max_mods | Maximum number of modifications per peptide. |
| min_precursor_charge | Minimum precursor charge considered. |
| max_precursor_charge | Maximum precursor charge considered. |
| min_precursor_mz | Minimum precursor m/z considered. |
| max_precursor_mz | Maximum precursor m/z considered. |
| min_fragment_mz | Minimum fragment m/z considered. |
| max_fragment_mz | Maximum fragment m/z considered. |
| quantification_method | Quantification method, for tools offering multiple strategies. |
| abundance_normalization_ions | Normalization applied to the abundances. `No normalization` when it is off; `Normalization enabled` when the tool only has an on/off switch; otherwise the tool's method name. |
| protein_inference | Protein inference method. |
| predictors_library | Library used for DIA analysis. ProteoBench does not currently support experimentally generated libraries, but some tools allow different in-silico-generated libraries. |
| scan_window | Scan window settings. |

`min_precursor_mz`/`max_precursor_mz`/`min_fragment_mz`/`max_fragment_mz` and
`predictors_library`/`scan_window` are only meaningful for DIA workflows and are typically "Not
parsed" for DDA-only tools. `semi_enzymatic` is currently only defined in the DDA ion JSON schema
(`json/Quant/quant_lfq_DDA_ion.json`); the DIA schemas don't declare it, though a parser can still
set it dynamically as a plain Python attribute.

## Parameters that will never be parsed

Some submission-form fields can't be retrieved from any tool's parameter or log file, because they
capture information only the submitter knows. For the quantification modules these are always left
for manual entry, identical across all modules and tools. De novo parsers may prefill
`postprocessing_performed` when the tool's own config records a postprocessing step (see
[De novo sequencing tools](#de-novo-sequencing-tools)); the submitter can still change it.

| Parameter | Description |
|---|---|
| postprocessing_performed | Whether any postprocessing (e.g. manual rescoring, custom filtering, merging of results) was applied after the search engine run. |
| postprocessing_description | Free-text description of the postprocessing performed, if any. |

## Tool-specific information

### AlphaDIA
*Parsed parameter file: log.txt
Example [here](https://github.com/Proteobench/ProteoBench/blob/main/test/params/log_alphadia_1.txt).*

| Parameter                | Parsed value |
|--------------------------|-------|
| software_name            |    AlphaDIA (fixed)   |
| software_version         |   Parsed from the first **version** key-value line in the log    |
| search_engine            |    AlphaDIA (fixed)   |
| search_engine_version    |   Not parsed as no difference with software_version    |
| ident_fdr_psm            |   **fdr** setting in **fdr** section of the config    |
| ident_fdr_peptide        |   Not parsed as not an option    |
|ident_fdr_protein         |   **fdr** setting in **fdr** section of the config    |
| enable_match_between_runs|    Set to True if **mbr_step_enabled** is True, else False   |
| precursor_mass_tolerance |   **target_ms1_tolerance** setting in **search** section of the config, formatted as `[-X ppm, X ppm]`    |
| fragment_mass_tolerance  |   **target_ms2_tolerance** setting in **search** section of the config, formatted as `[-X ppm, X ppm]`   |
| enzyme                   |   **enzyme** setting in **library_prediction** section of the config   |
| semi_enzymatic           |   Not parsed   |
| allowed_miscleavages     |   **missed_cleavages** setting in **library_prediction** section of the config    |
| min_peptide_length       |   Minimum value in **precursor_len** setting in **library_prediction** section of the config.<br>Extraction auto-detects older (<1.10) vs newer (≥1.10) AlphaDIA log formats    |
| max_peptide_length       |    Maximum value in **precursor_len** setting, same version-aware extraction as min_peptide_length   |
| fixed_mods               |    **fixed_modifications** setting in **library_prediction** section, homogenized to ProForma-like notation (e.g. `Oxidation@M` → `M[Oxidation]`, `Acetyl@Protein_N-term` → `Protein N-term[Acetyl]`, `Gln->pyro-Glu@Q^Any_N-term` → `N-term Q[Gln->pyro-Glu]`)   |
| variable_mods            |   **variable_modifications** setting in **library_prediction** section, homogenized to ProForma-like notation    |
| max_mods                 |    **max_var_mod_num** setting in **library_prediction** section of the config   |
| min_precursor_charge     |    Minimum value in **precursor_charge** setting, same version-aware extraction   |
| max_precursor_charge     |   Maximum value in **precursor_charge** setting, same version-aware extraction    |
| min_precursor_mz          |    Minimum value in **precursor_mz** setting in **library_prediction** section, same version-aware extraction   |
| max_precursor_mz          |    Maximum value in **precursor_mz** setting, same version-aware extraction   |
| min_fragment_mz          |    Minimum value in **fragment_mz** setting in **library_prediction** section, same version-aware extraction   |
| max_fragment_mz          |    Maximum value in **fragment_mz** setting, same version-aware extraction   |
| quantification_method    |    DirectLFQ (fixed)   |
| abundance_normalization_ions | **normalization_method** (`directlfq` → `DirectLFQ`; `DirectLFQ` when absent). For the directLFQ methods, the **normalize_lfq** (≤2.0) or **normalize_directlfq** (≥2.1) switch set to `False` → `No normalization` |
| protein_inference        |   **inference_strategy** in **fdr** section of the config    |
| predictors_library       |   AlphaPeptDeep (fixed)    |
| scan_window              |   Not parsed    |

### AlphaPept
*Parsed parameter file: .yaml
Example [here](https://github.com/Proteobench/ProteoBench/blob/main/test/params/alphapept_0.4.9.yaml).*

| Parameter                | Parsed value |
|--------------------------|-------------|
| software_name            |       AlphaPept (fixed)      |
| software_version         |      **version** in **summary** section of the config       |
| search_engine            |      AlphaPept (fixed)       |
| search_engine_version    |      Same as software_version       |
| ident_fdr_psm            |       **peptide_fdr** in **search** section of the config      |
| ident_fdr_peptide        |       Not parsed as not an option   |
| ident_fdr_protein        |      **protein_fdr** in **search** section of the config       |
| enable_match_between_runs|       **match** in **workflow** section of the config      |
| precursor_mass_tolerance |      **prec_tol** in **search** section of the config; unit is ppm if **ppm** flag (search section) is True, else Da; formatted as `[-X <unit>, X <unit>]`       |
| fragment_mass_tolerance  |      **frag_tol** in **search** section of the config, same unit logic as precursor_mass_tolerance       |
| enzyme                   |      **protease** in **fasta** section of the config; `trypsin` normalized to `Trypsin`       |
| semi_enzymatic           |      Not parsed       |
| allowed_miscleavages     |      **n_missed_cleavages** in **fasta** section of the config       |
| min_peptide_length       |      **pep_length_min** in **fasta** section of  the config       |
| max_peptide_length       |      **pep_length_max** in **fasta** section of the config       |
| fixed_mods               |       **mods_fixed** & **mods_fixed_terminal** & **mods_fixed_terminal_prot** in **fasta** section of the config;<br>codes named by their prefix from the AlphaPept parse-settings TOML (e.g. `cC`→`C[Carbamidomethyl]`, `oxM`→`M[Oxidation]`, `a<^`→`N-term[Acetyl]`, or `Protein N-term[Acetyl]` in a `*_terminal_prot` list); unknown prefixes kept as-is      |
| variable_mods            |      **mods_variable** & **mods_variable_terminal** & **mods_variable_terminal_prot** in **fasta** section of the config; same homogenization as fixed_mods      |
| max_mods                 |      **n_modifications_max** in **fasta** section of the config       |
| min_precursor_charge     |      **iso_charge_min** in **features** section of the config       |
| max_precursor_charge     |      **iso_charge_max** in **features** section of the config       |
| quantification_method    |      **lfq_ratio_min**, **max_lfq** & **mode** in **quantification** section of the config (optional section), combined into a dict then flattened to a human-readable string       |
| abundance_normalization_ions | Fixed to `Delayed normalization`: the scored column **ms1_int_sum_apex_dn** is the output of AlphaPept's delayed normalization |
| protein_inference        |      Not parsed       |
| predictors_library       |      Not parsed as not applicable       |
| scan_window              |      Not parsed       |

### DIA-NN
*Parsed parameter file: log.txt
Example [here](https://github.com/Proteobench/ProteoBench/blob/main/test/params/DIA-NN_cfg_directq.txt).*
DIA-NN parameters are parsed either from the command line string found in the log file or, if the --cfg flag is used (meaning a custom configuration file was used, which we do not have access to), the parameters are parsed from the free text underneath the command line string. For robust parameter parsing, we recommend not using the --cfg flag.

| Parameter                | Parsed value |
|--------------------------|-------------|
| software_name            |      DIA-NN (fixed)       |
| software_version         |      Parsed from log file header       |
| search_engine            |       DIA-NN (fixed)      |
| search_engine_version    |      Parsed from log file header       |
| ident_fdr_psm            |      No --cfg: value set for **--qvalue**<br>--cfg: parsed from line **Output will be filtered at X FDR**       |
| ident_fdr_peptide        |      Not parsed as not an option       |
| ident_fdr_protein        |      Not parsed as not an option (explicitly set to `None` when --cfg is used)       |
| enable_match_between_runs|      No --cfg: True if **--reanalyse** is set, else false<br>--cfg: True if **reanalyse them** (version <1.8) or **MBR enabled** (version >1.8) is mentioned       |
| precursor_mass_tolerance |      Value set for **--mass-acc-ms1**. If this parameter is not set, it means tolerance optimization<br>will be performed. In that case, as well as if --cfg is set, the value will be parsed from the first<br>occurence of the line **Recommended MS1 mass accuracy setting: X ppm**      |
| fragment_mass_tolerance  |      Value set for **--mass-acc**. If this parameter is not set, it means tolerance optimization will<br>be performed. In that case, as well as if --cfg is set, the value will be parsed from line<br>**Optimised mass accuracy: X ppm**      |
| enzyme                   |     No --cfg: value set for **--cut** (if absent entirely, defaults to `Trypsin/P`; a bare **--cut** flag with<br>no value means no-digestion mode → `No digestion`); `K*,R*`/`K*,R*,!P` normalized to `Trypsin/P`/`Trypsin`<br>--cfg: reconstructed from lines **In silico digest will involve cuts at X** and **But excluding cuts at X**,<br>then normalized the same way        |
| semi_enzymatic           |     Not parsed        |
| allowed_miscleavages     |     No --cfg: value set for **--missed-cleavages**<br>--cfg: parsed from line **Maximum number of missed cleavages set to X**        |
| min_peptide_length       |     No --cfg: value set for **--min-pep-len** (if not provided, default = 7)<br>--cfg: parsed from the line **Min peptide length set to X**        |
| max_peptide_length       |     No --cfg: value set for **--max-pep-len** (if not provided, default = 30)<br>--cfg: parsed from the line **Max peptide length set to X**        |
| fixed_mods               |     No --cfg: value set for **--mod**, plus any **--unimodN** command tokens (for DIA-NN ≥1.8 these are all<br>treated as fixed mods; for <1.8, `unimod4`/`unimod35` map specifically to fixed-Carbamidomethyl/<br>variable-Oxidation)<br>--cfg: parsed from the lines **X enabled as a fixed modification** and **Modification X with mass<br>delta X at X will be considered as fixed**<br>In both cases the raw value is homogenized to ProForma-like notation, named by UniMod accession from the DIA-NN parse-settings TOML<br>(e.g. `unimod4`, `UniMod:4`, `Carbamidomethyl (C)` → `C[Carbamidomethyl]`; site `*n` → `Protein N-term`, `n` → `N-term`; `STY` expanded per residue)        |
| variable_mods            |     No --cfg: value set for **--var-mod**<br>--cfg: parsed from line **Modification X with mass delta X at X will be considered as variable**<br>Homogenized to ProForma-like notation as for fixed_mods        |
| max_mods                 |      No --cfg: value set for **var-mods**<br>--cfg: parsed from line **Maximum number of variable modifications set to X**; defaults to `0`<br>if the line is not found       |
| min_precursor_charge     |      No --cfg: value set for **min-pr-charge** (if not provided, default = 1)<br>--cfg: parsed from line **Min precursor charge set to X**      |
| max_precursor_charge     |      No --cfg: value set for **max-pr-charge** (if not provided, default = 4)<br>--cfg: parsed from line **Max precursor charge set to X**      |
| min_precursor_mz          |  No --cfg: value set for **min-pr-mz** (if not provided, default = 300)<br>--cfg: parsed from line **Min precursor m/z set to X**      |
| max_precursor_mz          |  No --cfg: value set for **max-pr-mz** (if not provided, default = 1800)<br>--cfg: parsed from line **Max precursor m/z set to X**     |
| min_fragment_mz          |   No --cfg: value set for **min-fr-mz** (if not provided, default = 200)<br>--cfg: parsed from line **Min fragment m/z set to X**    |
| max_fragment_mz          |   No --cfg: value set for **max-fr-mz** (if not provided, default = 1800)<br>--cfg: parsed from line **Max fragment m/z set to X**    |
| quantification_method    |     No --cfg: either **Legacy** (if --direct-quant set), **QuantUMS high-accuracy** if --high-acc set,<br>or **QuantUMS high-precision** (default)<br>--cfg: parsed from line **X quantification mode** (last match used); defaults to `QuantUMS high-precision`<br>if not found       |
| abundance_normalization_ions | No --cfg: **--no-norm** → `No normalization`; **--global-norm** → `Global normalization`; **--no-rt-norm** → `No RT-dependent normalization`; **--sig-norm** → `RT & signal-dep. normalization` (checked in that order, so `--no-norm` wins over the others);<br>otherwise `RT-dependent normalization`.\*<br>--cfg: `No normalization` if the log contains **Normalisation disabled** |
| protein_inference        |      No --cfg: value set for **--pg-level** or **--no-prot-inf** (→ `Disabled`), with the mapping<br>{**0**: `Isoforms`, **1**: `Protein_names`, **2**: `Genes`}; defaults to `Genes` if unset<br>--cfg: parsed from line **Implicit protein grouping: X**, mapped via {isoform IDs, protein names, genes};<br>defaults to `Genes` if not matched       |
| predictors_library       |      No --cfg: either **DIA-NN** if **--predictor** is set, or **User defined speclib** if **--lib** is set to a path<br>--cfg: since --lib/--predictor aren't visible on the command line, falls back to the log body:<br>**Deep learning will be used to generate a new in silico spectral library** → DIA-NN;<br>a subsequent **Loading spectral library** line without that message → User defined speclib<br>Internally stored per RT/IM/MS2_int, flattened to a single string by post-processing     |
| scan_window              |       Parsed from line **Scan window radius set to X** (always taken from the log body, both with and<br>without --cfg)      |

\*The `--no-norm`/`--global-norm` checks currently use separate (non-`elif`) `if` statements in the parser, so the final unconditional check on `--sig-norm` can silently overwrite a `--no-norm`/`--global-norm` result unless `--sig-norm` is also present in the log — likely an unintentional bug worth fixing rather than documenting as intended behavior.

### FragPipe
*Parsed parameter file: .workflow
Example [here](https://github.com/Proteobench/ProteoBench/blob/main/test/params/fragpipe_older.workflow).*

This table applies to workflows saved by FragPipe 24 and earlier, which hold the
**diann.run-dia-nn** key. Workflows of FragPipe 25 and later are described in the next section.

| Parameter                | Parsed value |
|--------------------------|-------------|
| software_name            |      Either FragPipe or FragPipe (DIA-NN quant), depending on input        |
| software_version         |      Parsed from **# FragPipe version** (or **# FragPipePlus version**) comment line if present; otherwise from the header line via regex `FragPipe(?:Plus)? \((\d+\.\d+.*)\)`; otherwise from **workflow.saved-with-ver** (built-in workflow templates)        |
| search_engine            |      MSFragger (fixed)       |
| search_engine_version    |      Parsed from **# MSFragger version** comment line, or extracted from the MSFragger jar filename in **fragpipe-config.bin-msfragger** (regex `MSFragger-(.+)\.jar`)       |
| ident_fdr_psm            |      If not DIA-NN quant, parsed from **phi-report.filter**<br>if DIA-NN quant, parsed from **diann.q-value**       |
| ident_fdr_peptide        |      If not DIA-NN quant, parsed from **phi-report.filter**<br>if DIA-NN quant, not parsed      |
| ident_fdr_protein        |      If not DIA-NN quant, parsed from **phi-report.filter**<br>if DIA-NN quant, parsed from **diann.q-value**       |
| enable_match_between_runs|      If **quantitation.run-label-free-quant** is true, parsed from **ionquant.mbr**<br>if DIA-NN (**diann.run-dia-nn** true), true if **--reanalyse** appears in **diann.fragpipe.cmd-opts** or **diann.cmd-opts**, or if **diann.mbr** is true        |
| precursor_mass_tolerance |     Parsed from **msfragger.precursor_mass_lower** and **msfragger.precursor_mass_upper**; unit (ppm/Da) from **msfragger.precursor_mass_units**        |
| fragment_mass_tolerance  |     Parsed from **msfragger.fragment_mass_tolerance** (symmetric); unit (ppm/Da) from **msfragger.fragment_mass_units**      |
| enzyme                   |     Parsed from **msfragger.search_enzyme_name_1** and **msfragger.search_enzyme_name_2**; `stricttrypsin`→`Trypsin/P`, `trypsin`→`Trypsin`        |
| semi_enzymatic           |     Parsed from **msfragger.num_enzyme_termini** (True unless the value is `"2"`)        |
| allowed_miscleavages     |     Parsed from **msfragger.allowed_missed_cleavage_1**        |
| min_peptide_length       |     Parsed from **msfragger.digest_min_length**        |
| max_peptide_length       |     Parsed from **msfragger.digest_max_length**        |
| fixed_mods               |     Parsed from **msfragger.table.fix-mods**, converted to ProForma-like notation, named by mass from the FragPipe parse-settings TOML (falls back to the raw mass if unrecognized)        |
| variable_mods            |     Parsed from **msfragger.table.var-mods**, same ProForma conversion as fixed_mods; site codes `n`/`c` → `N-term`/`C-term`, `[`/`]` → `Protein N-term`/`Protein C-term` (e.g. `nQ` → `N-term Q[Gln->pyro-Glu]`), multi-residue sites expanded per residue        |
| max_mods                 |     Parsed from **msfragger.max_variable_mods_per_peptide**        |
| min_precursor_charge     |     FragPipe uses charge state information from data, if present. <br>So this value is set to 1 by default, but overwritten using **msfragger.misc.fragger.precursor-charge-lo** if **msfragger.override_charge** is set to True        |
| max_precursor_charge     |     FragPipe uses charge state information from data, if present. <br>So this value is set to None by default, but overwritten using **msfragger.misc.fragger.precursor-charge-hi** if **msfragger.override_charge** is set to True        |
| min_precursor_mz          |  Calculated by dividing the minimum peptide mass set for digestion (**msfragger.misc.fragger.digest-mass-lo**) by the maximum precursor charge |
| max_precursor_mz          |  Calculated by dividing the maximum peptide mass set for digestion (**msfragger.misc.fragger.digest-mass-hi**) by the minimum precursor charge     |
| min_fragment_mz          |   Not parsed    |
| max_fragment_mz          |   Not parsed    |
| quantification_method    |     If not DIA-NN quant, `IonQuant` if **quantitation.run-label-free-quant** is true and **ionquant.run-ionquant** is not false; otherwise not parsed<br>if DIA-NN quant with DIA-NN older than 1.9, parsed from **diann.quantification-strategy**: 0 → `Any LC (high accuracy)`, 1 → `Any LC (high precision)`, 2 → `Robust LC (high accuracy)`, 3 → `Robust LC (high precision)`<br>with DIA-NN 1.9 and later, parsed from **diann.quantification-strategy-2**: 0 → `Legacy (direct)`, 1 → `QuantUMS (high accuracy)`, 2 → `QuantUMS (high precision)`<br>The DIA-NN version comes from the `# DIA-NN version` line or from the path in **fragpipe-config.bin-diann**; without either, the bundled 1.8.2 beta 8 is assumed        |
| abundance_normalization_ions | If not DIA-NN quant, parsed from **ionquant.normalization**<br>if DIA-NN quant, not parsed        |
| protein_inference        |     If **protein-prophet.run-protein-prophet** is true, parsed from **protein-prophet.cmd-opts** (prefixed `"ProteinProphet: "`)        |
| predictors_library       |     If DIA-NN quant and **diann.library** is set, `"User defined speclib"`; if DIA-NN quant and unset, `"DIANN"`; otherwise not parsed        |
| scan_window              |     Not parsed        |

### FragPipe 25 and later
*Parsed parameter file: fragpipe.workflow
Examples: [DDA, LFQ-MBR](https://github.com/Proteobench/ProteoBench/blob/main/test/params/fragpipe_v25_DDA_LFQ-MBR.workflow),
[DIA, DIA-PredLib](https://github.com/Proteobench/ProteoBench/blob/main/test/params/fragpipe_v25_DIA_PredLib.workflow),
[DIA, transfer learning](https://github.com/Proteobench/ProteoBench/blob/main/test/params/fragpipe_v25_DIA_TL-PredLib.workflow),
[DIA, DIA-PredLib with DIA-NN](https://github.com/Proteobench/ProteoBench/blob/main/test/params/fragpipe_v25_DIA_PredLib_diann.workflow),
[DIA, DIA-EmpLib template](https://github.com/Proteobench/ProteoBench/blob/main/test/params/fragpipe_v25_DIA_EmpLib_template.workflow),
[DIA, entrapment module](https://github.com/Proteobench/ProteoBench/blob/main/test/params/fragpipe_v25_DIA_entrapment_PredLib.workflow).*

A workflow without the **diann.run-dia-nn** key is parsed with the FragPipe 25 layout. DIA
quantification runs when **dia.run-dia-quant** is true: with DIA-NN when **diann.run-diann** is
true, otherwise with FragDIA when **fragdia.run-fragdia** is true. Any other workflow is parsed as
DDA (Philosopher filtering, IonQuant quantification). "As for FragPipe 24 and earlier" refers to the
table above. A q-value (FDR) threshold of 1 or more filters nothing, so it is not parsed. In DIA
workflows, the precursor charge and m/z ranges are those of the spectral library that is searched
(see predictors_library): the prediction range of a FragCast library, the MSFragger-DIA search
range of an empirical library, and none for a user-defined library, whose range the workflow does
not state.

| Parameter                | Parsed value |
|--------------------------|-------------|
| software_name            | Either FragPipe or FragPipe (DIA-NN quant), depending on input |
| software_version         | As for FragPipe 24 and earlier |
| search_engine            | DDA: MSFragger (fixed)<br>DIA: MSFragger if predictors_library is `Empirical (MSFragger-DIA)`; otherwise the quantification engine, FragDIA or DIA-NN |
| search_engine_version    | MSFragger: as for FragPipe 24 and earlier<br>FragDIA or DIA-NN: parsed from the **# FragDIA version** or **# DIA-NN version** comment line; not parsed if the line is absent or reads `N/A` |
| ident_fdr_psm            | DDA: **phi-report.psm-fdr**<br>FragDIA: **fragdia.run-precursor-q**<br>DIA-NN: **diann.run-specific-precursor-qvalue**<br>Not parsed if the threshold is 1 or more |
| ident_fdr_peptide        | DDA: **phi-report.pep-fdr**<br>FragDIA: **fragdia.run-peptide-q**<br>DIA-NN: not parsed<br>Not parsed if the threshold is 1 or more |
| ident_fdr_protein        | DDA: **phi-report.prot-fdr**<br>FragDIA: **fragdia.global-protein-q**<br>DIA-NN: **diann.run-specific-protein-qvalue**<br>Not parsed if the threshold is 1 or more |
| enable_match_between_runs| DDA: **ionquant.mbr** if **quantitation.run-label-free-quant** is true<br>FragDIA: **fragdia.two-pass** (two-pass library refinement)<br>DIA-NN: **diann.mbr** |
| precursor_mass_tolerance | DDA: as for FragPipe 24 and earlier<br>FragDIA: **fragdia.precursor-tol**, formatted as `[-X ppm, X ppm]`. This is the configured value: with **fragdia.auto-tol** true, FragDIA sets the tolerance itself from the measured mass errors, never wider than this value<br>DIA-NN: value of **--mass-acc-ms1** in **diann.cmd-opts**, formatted as `[-X ppm, X ppm]`; `Automatic calibration` if not set |
| fragment_mass_tolerance  | DDA: as for FragPipe 24 and earlier<br>FragDIA: **fragdia.fragment-tol**, formatted and calibrated as the precursor tolerance<br>DIA-NN: value of **--mass-acc** in **diann.cmd-opts**, formatted as `[-X ppm, X ppm]`; `Automatic calibration` if not set |
| enzyme                   | As for FragPipe 24 and earlier |
| semi_enzymatic           | As for FragPipe 24 and earlier |
| allowed_miscleavages     | As for FragPipe 24 and earlier, except not parsed when missed cleavages are not counted: the cleavage is NONSPECIFIC (**msfragger.num_enzyme_termini** is `0`), **msfragger.search_enzyme_name_1** is `nonspecific` or `nocleavage`, or **msfragger.search_enzyme_cut_1** is `@` |
| min_peptide_length       | As for FragPipe 24 and earlier |
| max_peptide_length       | As for FragPipe 24 and earlier |
| fixed_mods               | As for FragPipe 24 and earlier |
| variable_mods            | As for FragPipe 24 and earlier |
| max_mods                 | As for FragPipe 24 and earlier |
| min_precursor_charge     | Predicted library (`FragCast` or `FragCast (transfer learning)`): **pred-spec-lib.min-charge**<br>Empirical library (`Empirical (MSFragger-DIA)`): **msfragger.misc.fragger.precursor-charge-lo**, whatever **msfragger.override_charge** says, because DIA MS2 scans carry no precursor charge and MSFragger-DIA always searches this charge range<br>User-defined library (`User defined speclib`): not parsed<br>Otherwise (DDA, or DIA without a library): 1, overwritten by **msfragger.misc.fragger.precursor-charge-lo** if **msfragger.override_charge** is true |
| max_precursor_charge     | Predicted library: **pred-spec-lib.max-charge**<br>Empirical library: **msfragger.misc.fragger.precursor-charge-hi**, whatever **msfragger.override_charge** says<br>User-defined library: not parsed<br>Otherwise (DDA, or DIA without a library): None, overwritten by **msfragger.misc.fragger.precursor-charge-hi** if **msfragger.override_charge** is true |
| min_precursor_mz         | Predicted library: **pred-spec-lib.min-precursor-mz**<br>User-defined library: not parsed<br>Otherwise (DDA, empirical library, or DIA without a library): **msfragger.misc.fragger.precursor-mz-lo** |
| max_precursor_mz         | Predicted library: **pred-spec-lib.max-precursor-mz**<br>User-defined library: not parsed<br>Otherwise (DDA, empirical library, or DIA without a library): **msfragger.misc.fragger.precursor-mz-hi** |
| min_fragment_mz          | Predicted library (`FragCast` or `FragCast (transfer learning)`), unless **fragpipe-config.use-prediction-server** is true: the last **--min-frag-mz** value in **pred-spec-lib.cmd-opts** (options split at whitespace, with quotes grouping text). The `--min-frag-mz=<value>` form is not read, because FragCast does not accept it. Not parsed if the flag is not set or its value is not a number<br>Otherwise: not parsed |
| max_fragment_mz          | Not parsed (FragCast has no option for a maximum fragment m/z) |
| quantification_method    | DDA: `IonQuant` if **quantitation.run-label-free-quant** is true; otherwise not parsed<br>FragDIA: `FragDIA (<intensity mode>)` from **fragdia.intensity-mode**, followed by `, MaxLFQ` if **fragdia.maxlfq** is true, e.g. `FragDIA (blend), MaxLFQ`<br>DIA-NN: the label of **diann.quantification-strategy-2** (`Legacy (direct)`, `QuantUMS (high accuracy)` or `QuantUMS (high precision)`) for DIA-NN 1.9 and later, or when the workflow states no DIA-NN version; the label of **diann.quantification-strategy** for older DIA-NN, numbered from 0 as in FragPipe: 0 `Any LC (high accuracy)`, 1 `Any LC (high precision)`, 2 `Robust LC (high accuracy)`, 3 `Robust LC (high precision)` |
| abundance_normalization_ions | DDA: **ionquant.normalization** (False if `0`, else True)<br>FragDIA: **fragdia.normalization**<br>DIA-NN: **diann.diann-normalize-intensity** |
| protein_inference        | DDA: if **protein-prophet.run-protein-prophet** is true and the Validation tab runs (**run-validation-tab** is not false), parsed from **protein-prophet.cmd-opts** (prefixed `"ProteinProphet: "`)<br>DIA-NN: if **diann.redo-protein-inference** is true, `DIA-NN`, because FragPipe then gives DIA-NN the FASTA and DIA-NN infers the protein groups; `DIA-NN (relaxed)` if the **# DIA-NN version** comment line states a version older than 2.0, for which FragPipe also passes **--relaxed-prot-inf**. Otherwise (FragPipe passes **--no-prot-inf**), the ProteinProphet run, parsed as for DDA, or not parsed if ProteinProphet does not run. The built-in DIA-PredLib workflow, which does not run MSFragger, has the Validation tab off (**run-validation-tab** is false)<br>FragDIA: `FragDIA`, because FragPipe runs FragDIA with **--protein-inference 1**. A ProteinProphet run in the same workflow is then not reported, because it only serves the MSFragger search that builds the library or the training data. If the last **--protein-inference** value in **fragdia.cmd-opts** (`--protein-inference 0` or `--protein-inference=0`) is `0`, FragDIA takes each precursor's protein from the library: with an empirical library (`Empirical (MSFragger-DIA)`), the ProteinProphet run is reported as for DDA, unless **phi-report.dont-use-prot-proph-file** is true; otherwise not parsed |
| predictors_library       | DDA: not parsed<br>DIA, checked in this order: `User defined speclib` if a library file is set in **fragdia.library** (FragDIA) or **diann.library** (DIA-NN); `FragCast (transfer learning)` if **pred-spec-lib.run-pred-spec-lib** and **transfer-learning.run-transfer-learning** are true; `FragCast` if **pred-spec-lib.run-pred-spec-lib** is true; `Empirical (MSFragger-DIA)` if **speclibgen.run-speclibgen** is true |
| scan_window              | Not parsed |

### i2MassChroQ
*Parsed parameter file: Project parameters.tsv
Example [here](https://github.com/Proteobench/ProteoBench/blob/main/test/params/i2mq_result_parameters.tsv).*

| Parameter                | Parsed value |
|--------------------------|-------------|
| software_name            |      i2MassChroQ (fixed)       |
| software_version         |      Parsed from **i2MassChroQ_VERSION**       |
| search_engine            |      Parsed from **AnalysisSoftware_name** (X!Tandem path normalizes `"X! "` → `"X!"`)       |
| search_engine_version    |      Parsed from **AnalysisSoftware_version**       |
| ident_fdr_psm            |      Parsed from **psm_fdr**       |
| ident_fdr_peptide        |      Parsed from **peptide_fdr**       |
| ident_fdr_protein        |      Parsed from **protein_fdr**       |
| enable_match_between_runs|      Parsed from **mcq_mbr**       |
| precursor_mass_tolerance |      Parsed from either **sage_precursor_tol** or **spectrum, parent monoisotopic mass error minus/plus**,<br> depending on search engine used       |
| fragment_mass_tolerance  |      Parsed from either **sage_fragment_tol** or **spectrum, fragment monoisotopic mass error**<br> (single symmetric value, not separate minus/plus), depending on search engine used       |
| enzyme                   |      If Sage is used: parsed from **sage_database_enzyme_cleave_at**, **sage_database_enzyme_restrict**, **sage_database_enzyme_c_terminal**<br>if X!Tandem is used: parsed from **protein, cleavage site**       |
| semi_enzymatic           |      If X!Tandem: parsed from **protein, cleavage semi**<br>if Sage: hardcoded `False` (the config's semi-enzymatic setting is not propagated)       |
| allowed_miscleavages     |      If X!Tandem: parsed from **scoring, maximum missed cleavage sites**, overridden by **refine, maximum missed cleavage sites** if **refine** = `"yes"`<br>if Sage: parsed from **sage_database_enzyme_missed_cleavages**       |
| min_peptide_length       |       Not parsed if X!Tandem is used <br> parsed from **sage_database_enzyme_min_len** if Sage is used      |
| max_peptide_length       |       Not parsed if X!Tandem is used <br> parsed from **sage_database_enzyme_max_len** if Sage is used      |
| fixed_mods               |       Parsed from either **sage_database_static_mods** or **residue, modification mass**, depending on search engine used; both converted to ProForma-like notation, named by mass from the i2MassChroQ parse-settings TOML (falls back to raw token)      |
| variable_mods            |       Parsed from either **sage_database_variable_mods** or **residue, potential modification mass**, depending on search engine used, with same ProForma conversion.<br>For X!Tandem, also appends `Protein N-term[Acetyl]` if **protein, quick acetyl** = `"yes"` and `N-term[Pyro-glu]` if **protein, quick pyrolidone** = `"yes"`      |
| max_mods                 |       Not parsed if X!Tandem is used <br> parsed from **sage_database_max_variable_mods** if Sage is used      |
| min_precursor_charge     |       Not parsed if X!Tandem is used <br> parsed from **sage_precursor_charge** if Sage is used       |
| max_precursor_charge     |       Parsed from either **sage_precursor_charge** or **spectrum, maximum parent charge**, depending on search engine used      |
| quantification_method    |       Not parsed      |
| abundance_normalization_ions | Parsed from **mcqr_normalization_method** (both X!Tandem and Sage paths); the exported `area` is MCQR's normalized `areanorm`. `no.norm` → `No normalization` |
| protein_inference        |       Not parsed      |
| predictors_library       |       Not parsed      |
| scan_window              |       Not parsed      |

### MaxQuant
*Parsed parameter file: mqpar.xml
Example [here](https://github.com/Proteobench/ProteoBench/blob/main/test/params/mqpar1.5.3.30_MBR.xml).*

| Parameter                | Parsed value |
|--------------------------|-------------|
| software_name            |      MaxQuant (fixed)       |
| software_version         |      Parsed from **maxQuantVersion**       |
| search_engine            |      Andromeda (fixed)       |
| search_engine_version    |      Not parsed       |
| ident_fdr_psm            |      Parsed from **peptideFdr***       |
| ident_fdr_peptide        |      Not parsed       |
| ident_fdr_protein        |      Parsed from **proteinFdr**       |
| enable_match_between_runs|      Parsed from **matchBetweenRuns**       |
| precursor_mass_tolerance |      Parsed from **mainSearchTol** (unit always ppm)       |
| fragment_mass_tolerance  |      Parsed from **MatchTolerance**; unit is ppm if **MatchToleranceInPpm** is true, otherwise Da       |
| enzyme                   |      Parsed from **\<enzymes>\<string\>**       |
| semi_enzymatic           |      Parsed from **enzymeMode** (False only if mode = 0, i.e. "Fully specific")       |
| allowed_miscleavages     |      Parsed from **maxMissedCleavages**       |
| min_peptide_length       |      Parsed from **minPepLen** (version < 2.6) or **minPeptideLength** (version >= 2.6)       |
| max_peptide_length       |      Not parsed (always `None`)†      |
| fixed_mods               |      Parsed from **fixedModifications**, converted to ProForma-like notation (expands multi-residue mods, e.g. `Phospho (STY)` → `S[Phospho], T[Phospho], Y[Phospho]`; terminal qualifiers kept as-is; names from the MaxQuant parse-settings TOML, e.g. `Cys-Cys` → `C[Disulfide]`)       |
| variable_mods            |      Parsed from **variableModifications**, same ProForma conversion as fixed_mods       |
| max_mods                 |      Parsed from **maxNmods**       |
| min_precursor_charge     |      Not parsed       |
| max_precursor_charge     |      Parsed from **maxCharge**       |
| min_precursor_mz          |  Not parsed |
| max_precursor_mz          |  Not parsed†     |
| min_fragment_mz          |   Not parsed    |
| max_fragment_mz          |   Not parsed    |
| quantification_method    |      Not parsed       |
| abundance_normalization_ions | Fixed to `No normalization`: ProteoBench scores evidence.txt **Intensity**, which MaxLFQ normalization (**lfqNormType**) does not change |
| protein_inference        |      Not parsed       |
| predictors_library       |      Not parsed       |
| scan_window              |      Not parsed       |

\*This may seem incorrect. However, when the setting **PSM FDR** is changed in the GUI, this affects the peptideFdr setting in the mqpar.xml.<br>There does not seem to be a peptide FDR setting in the GUI.

†Earlier versions of this parser derived `max_peptide_length` from **maxPeptideLengthForUnspecificSearch** for DIA runs, and calculated `max_precursor_mz` from **maxPeptideMass** divided by the minimum precursor charge. Both branches are absent from the current `maxquant.py`, so these two fields are unconditionally not parsed.

A separate `maxdia.py` parser exists that delegates to MaxQuant's parser (`extract_params_mq`) and adds MaxDIA-specific fields (DIA min/max peptide length, DIA min/max precursor charge, precursor/fragment tolerances, library type, quantification method). It is **not** currently registered in `QuantModule.EXTRACT_PARAMS_DICT`, so it is not selectable from the web interface or `make_submission()`; its module-level imports also reference `maxquant` directly rather than the fully qualified `proteobench.io.params.maxquant` path.

### MetaMorpheus
*MetaMorpheus requires two files: the search task settings TOML file and a plain-text version file (e.g. `allResults.txt`), uploaded in either order — `identify_file_type()` detects which is which.
Example TOML [here](https://github.com/Proteobench/ProteoBench/blob/main/test/params/metamorpheus_search_task_config.toml).
Example version file [here](https://github.com/Proteobench/ProteoBench/blob/main/test/params/metamorpheus_version_result.txt).*

| Parameter                | Parsed value |
|--------------------------|-------------|
| software_name            |      MetaMorpheus (fixed)       |
| software_version         |      Parsed from the third whitespace-separated token of the version file's first line       |
| search_engine            |      MetaMorpheus (fixed)       |
| search_engine_version    |      Not parsed (explicitly set to `None`)       |
| ident_fdr_psm            |      Parsed from **CommonParameters.QValueThreshold**       |
| ident_fdr_peptide        |      Not parsed (explicitly set to `None`)       |
| ident_fdr_protein        |      Not parsed (explicitly set to `None`)       |
| enable_match_between_runs|      Parsed from **SearchParameters.MatchBetweenRuns**       |
| precursor_mass_tolerance |      Parsed from **CommonParameters.PrecursorMassTolerance** (e.g. `"±20.0000 PPM"`), formatted as `[-X ppm, X ppm]` or `[-X Da, X Da]`       |
| fragment_mass_tolerance  |      Parsed from **CommonParameters.ProductMassTolerance**, same formatting       |
| enzyme                   |      Parsed from **CommonParameters.DigestionParams.Protease**       |
| semi_enzymatic           |      Parsed from **CommonParameters.DigestionParams.FragmentationTerminus** (True unless the value is `"Both"`)       |
| allowed_miscleavages     |      Parsed from **CommonParameters.DigestionParams.MaxMissedCleavages**       |
| min_peptide_length       |      Parsed from **CommonParameters.DigestionParams.MinPeptideLength**       |
| max_peptide_length       |      Parsed from **CommonParameters.DigestionParams.MaxPeptideLength**       |
| fixed_mods               |      Parsed from **CommonParameters.ListOfModsFixed**, converted from MetaMorpheus's `"{mod} on {residue}"` format to ProForma-like notation, named from the MetaMorpheus parse-settings TOML; mods that mzLib restricts to a terminus are placed there (e.g. `Acetylation on X` → `Protein N-term[Acetyl]`)       |
| variable_mods            |      Parsed from **CommonParameters.ListOfModsVariable**, same conversion as fixed_mods       |
| max_mods                 |      Parsed from **CommonParameters.DigestionParams.MaxModsForPeptide**       |
| min_precursor_charge     |      Not parsed if **CommonParameters.UseProvidedPrecursorInfo** is true (the MetaMorpheus default; the scan-header charge is then searched without a charge limit)<br>If false, parsed from **CommonParameters.PrecursorDeconvolutionParameters.MinAssumedChargeState**       |
| max_precursor_charge     |      Not parsed if **CommonParameters.UseProvidedPrecursorInfo** is true (the MetaMorpheus default; the scan-header charge is then searched without a charge limit)<br>If false, parsed from **CommonParameters.PrecursorDeconvolutionParameters.MaxAssumedChargeState**       |
| min_precursor_mz          |  Not parsed |
| max_precursor_mz          |  Not parsed     |
| min_fragment_mz          |   Not parsed    |
| max_fragment_mz          |   Not parsed    |
| quantification_method    |      FlashLFQ (fixed)       |
| abundance_normalization_ions | **SearchParameters.Normalize** → `No normalization` / `Normalization enabled` |
| protein_inference        |      `Parsimony` if **SearchParameters.DoParsimony** is True, otherwise not parsed (`None`)       |
| predictors_library       |      Not parsed       |
| scan_window              |      Not parsed       |

### MSAID*
*Parsed parameter file: experiment_details.csv
Example [here](https://github.com/Proteobench/ProteoBench/blob/main/test/params/MSAID_default_params.csv)*.

| Parameter                | Parsed value |
|--------------------------|-------------|
| software_name            |      MSAID (default)       |
| software_version         |      Not parsed       |
| search_engine            |      Parsed from **Algorithm**       |
| search_engine_version    |      Parsed from **Algorithm**       |
| ident_fdr_psm            |      0.01 (fixed)       |
| ident_fdr_peptide        |      0.01 (fixed)       |
| ident_fdr_protein        |      0.01 (fixed)       |
| enable_match_between_runs|      True if **Quan in all file** or **MBR** is found in **quantification_method**      |
| precursor_mass_tolerance |      Not parsed       |
| fragment_mass_tolerance  |      Parsed from **Fragment Mass Tolerance**       |
| enzyme                   |      Parsed from **Enzyme**       |
| semi_enzymatic           |      Parsed from **Enzyme Specificity** (True unless the value is `"full"`)       |
| allowed_miscleavages     |      Parsed from **Max. Missed Cleavage Sites**       |
| min_peptide_length       |      Parsed from **Min. Peptide Length**       |
| max_peptide_length       |      Parsed from **Max. Peptide Length**       |
| fixed_mods               |      Parsed from **Static Modifications**, homogenized as for MaxQuant       |
| variable_mods            |      Parsed from **Variable Modifications**, homogenized as for MaxQuant (`Acetylation (N-term)` → `N-term[Acetyl]`)       |
| max_mods                 |      Parsed from **Maximum Number of Modifications**       |
| min_precursor_charge     |      Parsed from **Min. Peptide Charge**       |
| max_precursor_charge     |      Parsed from **Max. Peptide Charge**       |
| min_precursor_mz          |  Not parsed |
| max_precursor_mz          |  Not parsed     |
| min_fragment_mz          |   Not parsed    |
| max_fragment_mz          |   Not parsed    |
| quantification_method    |      Parsed from **Quantification Type**       |
| abundance_normalization_ions | Not parsed       |
| protein_inference        |      Not parsed       |
| predictors_library       |      Parsed from **Prediction Model**       |
| scan_window              |      Not parsed       |

*ProteoBench's compatibility with MSAID output is still a work in progress.

### MSAngel
*Parsed parameter file: .json
Example [here](https://github.com/Proteobench/ProteoBench/blob/main/test/params/MSAngel_Xtandem-export-param.json).*
(A Mascot-flavored example also exists at `test/params/MSAngel_fromRAWtoQUANT-Mascot-export-param.json` but is not currently linked from the docs.)

| Parameter                | Parsed value |
|--------------------------|-------------|
| software_name            |      MSAngel (fixed)       |
| software_version         |      Parsed from **msAngelVersion**       |
| search_engine            |      Parsed from **searchEnginesWithForms**       |
| search_engine_version    |      Not parsed       |
| ident_fdr_psm            |      Parsed from **psmExpectedFdr** in **validationConfig** (divided by 100)       |
| ident_fdr_peptide        |      Not parsed       |
| ident_fdr_protein        |      Not parsed       |
| enable_match_between_runs|      True (fixed)      |
| precursor_mass_tolerance |      Parsed from **TOL** and **TOLU** in the **paramMap** section if Mascot is used<br> Parsed from **precursorTolerance** and **precursorAccuracyType** in the **paramMap** section if X!Tandem is used       |
| fragment_mass_tolerance  |      Not parsed if Mascot is used<br>Parsed from **fragmentIonMZTolerance** and **fragmentAccuracyType** in the **paramMap** section if X!Tandem is used       |
| enzyme                   |      Parsed from **CLE** in the **paramMap** section if Mascot is used (normalized to a canonical enzyme name)<br>Parsed from **enzymes** in **digestionParameters** in the **paramMap** section if X!Tandem is used (normalized to a canonical enzyme name)       |
| semi_enzymatic           |      Not parsed       |
| allowed_miscleavages     |      Parsed from **ERRORTOLERANT** in the **paramMap** section if Mascot is used\*<br>Parsed from **nMissedCleavages** in **digestionParameters** in the **paramMap** section if X!Tandem is used       |
| min_peptide_length       |      Not parsed       |
| max_peptide_length       |      Not parsed      |
| fixed_mods               |      Parsed from **MODS** in the **paramMap** section if Mascot is used<br>Parsed from **fixedModifications** in **modificationParameters** in the **paramMap** section if X!Tandem is used      |
| variable_mods            |      Parsed from **IT_MODS** in the **paramMap** section if Mascot is used<br>Parsed from **variableModifications** in **modificationParameters** in the **paramMap** section if X!Tandem is used.<br> Special parsing of the **data** section if proteinQuickAcetyl (`Protein N-term[Acetyl]`) and/or quickPyrolidone (`N-term Q[Gln->pyro-Glu], N-term E[Glu->pyro-Glu]`) are toggled; X!Tandem names mapped to the UniMod names in the results (`Acetylation` → `Acetyl`)       |
| max_mods                 |      Not parsed       |
| min_precursor_charge     |      Parsed from **CHARGE** in the **paramMap** section if Mascot is used<br>Parsed from **minChargeSearched** in the **paramMap** section if X!Tandem is used       |
| max_precursor_charge     |      Parsed from **CHARGE** in the **paramMap** section if Mascot is used<br>Parsed from **maxChargeSearched** in the **paramMap** section if X!Tandem is used       |
| quantification_method    |      Parsed from **quantMethod** type in the **quantitationConfig** section (both Mascot and X!Tandem)       |
| abundance_normalization_ions | Parsed from **quantitationConfig.lfqConfig.masterMapCreationConfig.normalizationMethod** (sets the exported `abundance_` columns); `NONE` → `No normalization` |
| protein_inference        |      Not parsed       |
| predictors_library       |      Not parsed       |
| scan_window              |      Not parsed       |

\*For the Mascot path, the code first sets `allowed_miscleavages` from **PFA**, but a subsequent chained assignment immediately overwrites it with the **ERRORTOLERANT** flag value (also stored as a separate, undocumented `second_pass` field). The final stored value is therefore always the ERRORTOLERANT flag, not the PFA-derived value — this looks like an unintentional bug rather than intended behavior.

### MuMDIA
*File parsed: `experiment_manifest.json`, written beside the report tables of a multi-run search.
Example [here](https://github.com/Proteobench/ProteoBench/blob/main/test/params/mumdia_experiment_manifest.json).*

`config_json` below is the resolved configuration the manifest stores as a JSON string: every key
with the value the search used, defaults included.

| Parameter                | Parsed value |
|--------------------------|--------------|
| software_name            | MuMDIA (fixed) |
| software_version         | **mumdia_version** |
| search_engine            | MuMDIA (fixed) |
| search_engine_version    | **mumdia_version** |
| ident_fdr_psm            | **experiment.report.q_threshold**: the experiment-wide precursor q-value that selects the rows of `precursors.tsv` |
| ident_fdr_peptide        | not parsed (the peptide q-value is a column of the table, not a row filter) |
| ident_fdr_protein        | not parsed (as above) |
| enable_match_between_runs | True unless **experiment.mbr** is `none` |
| precursor_mass_tolerance | **extract.prec_tol_ppm** of `config_json`, symmetric |
| fragment_mass_tolerance  | **extract.frag_tol_ppm** of `config_json`, symmetric (the configured value; a search with mass calibration replaces it with a learned tolerance) |
| enzyme                   | **digest.enzyme** of `config_json`; not parsed for an imported library |
| allowed_miscleavages     | **digest.missed_cleavages**; not parsed for an imported library |
| min_peptide_length       | **digest.min_len**; not parsed for an imported library |
| max_peptide_length       | **digest.max_len**; not parsed for an imported library |
| fixed_mods               | **peptidoforms.fixed_mods**; not parsed for an imported library |
| variable_mods            | **peptidoforms.variable_mods**; not parsed for an imported library |
| max_mods                 | **peptidoforms.max_variable_mods**; not parsed for an imported library |
| min_precursor_charge     | **peptidoforms.charge_min**; not parsed for an imported library |
| max_precursor_charge     | **peptidoforms.charge_max**; not parsed for an imported library |
| min_precursor_mz, max_precursor_mz, min_fragment_mz, max_fragment_mz | not parsed |
| quantification_method    | built from **quant.fragment_selection** and **quant.window_centre** |
| protein_inference        | not parsed |
| abundance_normalization_ions | **experiment.cross_run_normalisation.method** (the normalisation of the `recipe_<run>` columns) and **experiment.lfq_normalisation.method** (that of the `normalised_<run>` columns), each when it ran |
| predictors_library       | **model_identities.fragment_predictor** and **model_identities.rt_predictor** |
| scan_window              | not parsed |

A search is on an imported library when **model_identities.fragment_predictor** is
`imported-library`. The library was then built outside the search, so its digestion settings are
not in the manifest and are entered on the submission form.

### PEAKS
*Parsed parameter file: parameters.txt
Example [here](https://github.com/Proteobench/ProteoBench/blob/main/test/params/PEAKS_diaPASEF.txt).*
(Additional example variants also exist: `PEAKS_parameters.txt`, `PEAKS_parameters_DDA.txt`, `PEAKS_parameters_DDA_new.txt`, `PEAKS_parameters_DIA.txt`.)

| Parameter                | Parsed value |
|--------------------------|-------------|
| software_name            |      PEAKS (fixed)       |
| software_version         |      Parsed from line **PEAKS Version: X**       |
| search_engine            |       PEAKS (fixed)      |
| search_engine_version    |      Parsed from line **PEAKS Version: X**       |
| ident_fdr_psm            |      Parsed from either **Precursor FDR: X** or **PSM FDR: X**       |
| ident_fdr_peptide        |      Parsed from line **Peptide FDR: X**       |
| ident_fdr_protein        |      Parsed from line **Protein Group FDR: X**       |
| enable_match_between_runs|      Parsed from line **Match Between Run: X**      |
| precursor_mass_tolerance |      Parsed from line **Precursor Mass Error Tolerance: X** (falls back to 40 ppm if the value is "System Default")       |
| fragment_mass_tolerance  |      Parsed from line **Fragment Mass Error Tolerance: X** (falls back to 40 ppm if the value is "System Default")       |
| enzyme                   |      Parsed from line **Enzyme: X**       |
| semi_enzymatic           |      Parsed from line **Digest Mode: X** (True unless the value is `"Specific"`)       |
| allowed_miscleavages     |      Parsed from line **Max Missed Cleavage: X**       |
| min_peptide_length       |      Parsed from line **Peptide Length between: X** or **Peptide Length Range: X**       |
| max_peptide_length       |      Parsed from line **Peptide Length between: X** or **Peptide Length Range: X**     |
| fixed_mods               |      Parsed as the elements between **Fixed Modifications:** and **Variable Modifications**      |
| variable_mods            |      Parsed as the elements between **Variable Modifications:** and **Database:**       |
| max_mods                 |      Parsed from line **Max Variable PTM per Peptide: X**       |
| min_precursor_charge     |      Parsed from line **Precursor Charge between: X** or **Charge between: X**       |
| max_precursor_charge     |      Parsed from line **Precursor Charge between: X** or **Charge between: X**       |
| min_precursor_mz          |  Parsed from line **Precursor M/Z between:** (DIA) |
| max_precursor_mz          |  Parsed from line **Precursor M/Z between:** (DIA)     |
| min_fragment_mz          |   Parsed from line **Fragment M/Z between:** (DIA)    |
| max_fragment_mz          |   Parsed from line **Fragment M/Z between:** (DIA)    |
| quantification_method    |      Parsed from line **LFQ Method: X**       |
| abundance_normalization_ions | Parsed from line **Normalization Method: X**       |
| protein_inference        |      Not parsed       |
| predictors_library       |      Not parsed       |
| scan_window              |      Not parsed       |

### ProlineStudio
*Parsed parameter file: .xlsx
Example [here](https://github.com/Proteobench/ProteoBench/blob/main/test/params/ProlineStudio_241024.xlsx).*

| Parameter                | Parsed value |
|--------------------------|-------------|
| software_name            |      ProlineStudio (fixed)       |
| software_version         |      If there is a **Dataset statistics and infos** sheet, it is parsed from **version**, otherwise not parsed       |
| search_engine            |      Parsed from **software_name** on **Search settings and infos** sheet       |
| search_engine_version    |      Parsed from **software_version** on **Search settings and infos** sheet       |
| ident_fdr_psm            |      Parsed from **psm_filter_expected_fdr** on **Import and filters** sheet       |
| ident_fdr_peptide        |      Not parsed       |
| ident_fdr_protein        |      Not parsed       |
| enable_match_between_runs|      Set to true if **cross assignment** is present in the rows of the **Quant config** sheet, else False      |
| precursor_mass_tolerance |      Parsed from **peptide_mass_error_tolerance** on **Search settings and infos** sheet       |
| fragment_mass_tolerance  |      Parsed from **fragment_mass_error_tolerance** on **Search settings and infos** sheet       |
| enzyme                   |      Parsed from **enzymes** on **Search settings and infos** sheet       |
| semi_enzymatic           |      Not parsed       |
| allowed_miscleavages     |      Parsed from **max_missed_cleavages** on **Search settings and infos** sheet       |
| min_peptide_length       |      Parsed from **psm_filter_2** on **Import and filters** sheet       |
| max_peptide_length       |      Not parsed      |
| fixed_mods               |      Parsed from **fixed_ptms** on **Search settings and infos** sheet, homogenized as for MaxQuant (`Any N-term` → `N-term`)       |
| variable_mods            |      Parsed from **variable_ptms** on **Search settings and infos** sheet, homogenized as for MaxQuant (e.g. `Gln->pyro-Glu (Any N-term Q)` → `N-term Q[Gln->pyro-Glu]`)      |
| max_mods                 |      Not parsed       |
| min_precursor_charge     |      Parsed as the minimal charge state found in **peptide_charge_states** on **Search settings and infos** sheet       |
| max_precursor_charge     |      Parsed as the maximal charge state found in **peptide_charge_states** on **Search settings and infos** sheet       |
| quantification_method    |      Not parsed       |
| abundance_normalization_ions | **peptide stat apply normalization** in the **Quant config** sheet → `No normalization` / `Normalization enabled` |
| protein_inference        |      Parsed from the row containing **"peptides selection method"** on the **Quant config** sheet (lowercased); not parsed if that row is absent      |
| predictors_library       |      Not parsed       |
| scan_window              |      Not parsed       |

### QuantMS
*QuantMS requires three files to be uploaded: a json file, a yml file with version information and an optional sdrf file.
Example json [here](https://github.com/Proteobench/ProteoBench/blob/main/test/params/quantms_1-3_dev.json).
Example yml [here](https://github.com/Proteobench/ProteoBench/blob/main/test/params/quantms_1-3_test-versions.yml).
Example sdrf [here](https://github.com/Proteobench/ProteoBench/blob/main/test/params/quantms_1-3.sdrf_config.tsv).*

| Parameter                | Parsed value |
|--------------------------|-------------|
| software_name            |      quantms (fixed)    |
| software_version         |      Parsed as the bigbio or nf-core/quantms version from the yml file       |
| search_engine            |      Parsed as a list of all the search engines found under the keys in the yml file that start with **SEARCHENGINE** (only **comet** and **msgf** are currently recognized; any other engine name raises an error)      |
| search_engine_version    |      Parsed as a list of the versions of all the search engines under the keys in the yml file that start with **SEARCHENGINE**       |
| ident_fdr_psm            |      Parsed from **psm_level_fdr_cutoff** from the json file       |
| ident_fdr_peptide        |      Not parsed       |
| ident_fdr_protein        |      Parsed from **protein_level_fdr_cutoff** from the json file      |
| enable_match_between_runs|      DDA only: True if **targeted_only** is false in the json file (unidentified features are matched to identified ones across runs); not parsed for DIA      |
| precursor_mass_tolerance |      Parsed from **precursor_mass_tolerance** (+ **precursor_mass_tolerance_unit**) from the json file      |
| fragment_mass_tolerance  |      Parsed from **fragment_mass_tolerance** (+ **fragment_mass_tolerance_unit**) from the json file      |
| enzyme                   |      Parsed from **enzyme** from the json file       |
| semi_enzymatic           |      Parsed from **num_enzyme_termini** from the json file (True if not equal to `"fully"`)     |
| allowed_miscleavages     |      Parsed from **allowed_missed_cleavages** from the json file       |
| min_peptide_length       |      Parsed from **min_peptide_length** from the json file       |
| max_peptide_length       |      Parsed from **max_peptide_length** from the json file     |
| fixed_mods               |      Parsed from **fixed_mods** from the json file, homogenized as for MaxQuant      |
| variable_mods            |      Parsed from **variable_mods** from the json file, homogenized as for MaxQuant       |
| max_mods                 |      Parsed from **max_mods** from the json file       |
| min_precursor_charge     |      Parsed from **min_precursor_charge** from the json file       |
| max_precursor_charge     |      Parsed from **max_precursor_charge** from the json file       |
| quantification_method    |      Parsed from **quantification_method** from the json file       |
| abundance_normalization_ions | Fixed to `No normalization`: the scored msstats input `Intensity` is never normalized (ProteomicsLFQ skips normalization when writing MSstats output; **normalize** only reaches TMT; DIA-NN output is converted from the raw `Precursor.Quantity`) |
| protein_inference        |      Parsed from **protein_inference_method** from the json file        |
| predictors_library       |      Not parsed       |
| scan_window              |      Not parsed       |

### Sage
*Parsed parameter file: .json
Example [here](https://github.com/Proteobench/ProteoBench/blob/main/test/params/sage_results.json) (also `test/params/sage_parameterfile.json`).*

| Parameter                | Parsed value |
|--------------------------|-------------|
| software_name            |      Sage (fixed)      |
| software_version         |      Parsed from **version**       |
| search_engine            |      Sage (fixed)       |
| search_engine_version    |      Parsed from **version**       |
| ident_fdr_psm            |      Not parsed       |
| ident_fdr_peptide        |      Not parsed       |
| ident_fdr_protein        |      Not parsed       |
| enable_match_between_runs|      True (fixed)      |
| precursor_mass_tolerance |      Parsed from **precursor_tol**       |
| fragment_mass_tolerance  |      Parsed from **fragment_tol**       |
| enzyme                   |      Parsed from **cleave_at** and **restrict** in the **database[enzyme]** section in the config       |
| semi_enzymatic           |      Parsed from **semi_enzymatic** in the **database[enzyme]** section in the config (bool; `null` → False)      |
| allowed_miscleavages     |      Parsed from **missed_cleavages** in the **database[enzyme]** section in the config       |
| min_peptide_length       |      Parsed from **min_len** in the **database[enzyme]** section in the config       |
| max_peptide_length       |      Parsed from **max_len** in the **database[enzyme]** section in the config (None if not set)      |
| fixed_mods               |      Parsed from **static_mods** in the **database** section in the config, mapped to ProForma-style mod names by mass from the Sage parse-settings TOML (`^`/`$` → `N-term`/`C-term`, `[`/`]` → `Protein N-term`/`Protein C-term`)      |
| variable_mods            |      Parsed from **variable_mods** in the **database** section in the config, mapped to ProForma-style mod names as for fixed_mods (e.g. `^Q` → `N-term Q[Gln->pyro-Glu]`)       |
| max_mods                 |      Parsed from **max_variable_mods** in the **database** section in the config       |
| min_precursor_charge     |      Parsed as first value from **precursor_charge** list       |
| max_precursor_charge     |      Parsed as last value from **precursor_charge** list       |
| quantification_method    |      Parsed from **lfq_settings** in the **quant** section in the config       |
| abundance_normalization_ions | Fixed to `No normalization`: Sage LFQ has no normalization setting |
| protein_inference        |      Not parsed        |
| predictors_library       |      Not parsed       |
| scan_window              |      Not parsed       |

### Spectronaut
*Parsed parameter file: .txt
Example [here](https://github.com/Proteobench/ProteoBench/blob/main/test/params/spectronaut_Experiment1_ExperimentSetupOverview_BGS_Factory_Settings.txt) (also `Spectronaut_dynamic.txt`, `Spectronaut_static.txt`, `Spectronaut_relative.txt`, one per calibration-method branch).*

| Parameter                | Parsed value |
|--------------------------|-------------|
| software_name            |      Spectronaut (fixed)      |
| software_version         |     Parsed from first line        |
| search_engine            |     Spectronaut (fixed)        |
| search_engine_version    |     Parsed from first line        |
| ident_fdr_psm            |     Parsed from line **Precursor Qvalue Cutoff: X**        |
| ident_fdr_peptide        |     Not parsed        |
| ident_fdr_protein        |     Parsed from line **Protein Qvalue Cutoff (Experiment): X**        |
| enable_match_between_runs|     False (fixed)       |
| precursor_mass_tolerance |     Set to **Dynamic**, if the calibration method is set to **Dynamic**<br>If the calibration method is set to **Static** or **Relative**, tolerances are extracted from line **MS1 Tolerance: X**, with Th or ppm units, respectively (resolved within the tolerance section matching the instrument's **Vendor**)       |
| fragment_mass_tolerance  |     Set to **Dynamic**, if the calibration method is set to **Dynamic**<br>If the calibration method is set to **Static** or **Relative**, tolerances are extracted from line **MS2 Tolerance: X**, with Th or ppm units, respectively        |
| enzyme                   |     Parsed from line **Enzymes / Cleavage Rules: X**        |
| semi_enzymatic           |     Parsed from line **Digest Type: X** (True unless the value is `"Specific"`)        |
| allowed_miscleavages     |     Parsed from line **Missed Cleavages: X**        |
| min_peptide_length       |     Parsed from line **Min Peptide Length: X**        |
| max_peptide_length       |     Parsed from line **Max Peptide Length: X**       |
| fixed_mods               |     Parsed from line **Fixed Modifications: X**, homogenized as for MaxQuant with names from the Spectronaut parse-settings TOML       |
| variable_mods            |     Parsed from line **Variable Modifications: X**, homogenized as for fixed_mods        |
| max_mods                 |     Parsed from line **Max Variable Modifications: X**        |
| min_precursor_charge     |     If Peptide Charge is set to False, not parsed<br>If not, parsed from line **Peptide Charge: X**        |
| max_precursor_charge     |     If Peptide Charge is set to False, not parsed<br>If not, parsed from line **Peptide Charge: X**        |
| min_precursor_mz          |  Not parsed |
| max_precursor_mz          |  Not parsed     |
| min_fragment_mz          |   Not parsed    |
| max_fragment_mz          |   Not parsed    |
| quantification_method    |     Parsed from line **Quantity MS Level: X**        |
| abundance_normalization_ions | **Cross-Run Normalization: False** → `No normalization`; **True** → `Cross-run (<Normalization Strategy>)`, e.g. `Cross-run (Automatic)` |
| protein_inference        |     Parsed from line **Inference Algorithm: X**        |
| predictors_library       |     Not parsed        |
| scan_window              |     Parsed from line **XIC IM Extraction Window: X**        |

### Wombat
*Parsed parameter file: .yaml
Example [here](https://github.com/Proteobench/ProteoBench/blob/main/test/params/wombat_params.yaml).*

| Parameter                | Parsed value |
|--------------------------|-------------|
| software_name            |      Wombat (fixed)       |
| software_version         |       Parsed from **version**      |
| search_engine            |      various (fixed)       |
| search_engine_version    |      Not parsed (assignment present in source but commented out)       |
| ident_fdr_psm            |      Parsed from **ident_fdr_psm**       |
| ident_fdr_peptide        |      Parsed from **ident_fdr_peptide**       |
| ident_fdr_protein        |       Parsed from **ident_fdr_protein**      |
| enable_match_between_runs|      Parsed from **enable_match_between_runs**      |
| precursor_mass_tolerance |       Parsed from **precursor_mass_tolerance**      |
| fragment_mass_tolerance  |      Parsed from **fragment_mass_tolerance**       |
| enzyme                   |     Parsed from **enzyme** (title-cased to "Trypsin" if the value is "trypsin")        |
| semi_enzymatic           |     Not parsed        |
| allowed_miscleavages     |      Parsed from **miscleavages**       |
| min_peptide_length       |      Parsed from **min_peptide_length**       |
| max_peptide_length       |      Parsed from **max_peptide_length**      |
| fixed_mods               |     Parsed from **fixed_mods**, `<name> of <site>` converted as for MSAngel X!Tandem (multi-residue sites such as `S,T,Y` expanded per residue)       |
| variable_mods            |     Parsed from **variable_mods**, converted as for fixed_mods       |
| max_mods                 |      Parsed from **max_mods**       |
| min_precursor_charge     |      Parsed from **min_precursor_charge**       |
| max_precursor_charge     |      Parsed from **max_precursor_charge**       |
| quantification_method    |      Parsed from **quantification_method**       |
| abundance_normalization_ions | Parsed from **normalization_method**       |
| protein_inference        |      Parsed from **protein_inference**       |
| predictors_library       |      Not parsed       |
| scan_window              |      Not parsed       |

## De novo sequencing tools

The `denovo_DDA_HCD` module uses a different, smaller set of parameter fields (defined in `proteobench/io/params/json/denovo/denovo_DDA_HCD.json`) than the quantification modules above:

| Parameter                | Description                                                                                                     |
|--------------------------|-------------------------------------------------------------------------------------------------------------------|
| software_name            | Name of the software tool.                                                                                       |
| software_version         | Version of the software tool.                                                                                    |
| checkpoint               | Identifier of the model checkpoint used for prediction.                                                          |
| n_beams                  | Number of beams used in beam-search decoding (1 typically means greedy search).                                  |
| n_peaks                  | Number of peaks considered per spectrum.                                                                         |
| precursor_mass_tolerance | Precursor mass tolerance used for matching (unit as reported by the tool).                                       |
| min_peptide_length       | Minimum peptide length considered.                                                                                |
| max_peptide_length       | Maximum peptide length considered.                                                                                |
| min_mz / max_mz          | Minimum / maximum fragment m/z considered.                                                                        |
| min_intensity / max_intensity | Minimum / maximum peak intensity considered.                                                                 |
| tokens                   | The possible predicted tokens (amino acids and modifications known to the model).                                 |
| min_precursor_charge / max_precursor_charge | Minimum / maximum precursor charge allowed.                                                     |
| remove_precursor_tol     | Tolerance window around the precursor m/z within which peaks are removed before prediction.                       |
| isotope_error_range      | Allowed isotope error range (e.g. `"[0, 2]"`).                                                                     |
| decoding_strategy        | Decoding strategy used (e.g. "greedy search", "beam search").                                                     |
| postprocessing_performed | Whether a step was applied to the decoder's predictions after decoding. See *Postprocessing* below.               |
| postprocessing_description | Short description of that step, if any.                                                                       |

**Postprocessing.** A step counts as postprocessing when it takes the predictions the decoder
produced and changes them afterwards, for example refinement of the sequences by a second model or
rescoring of the predictions. A model that is itself the decoder is not postprocessing, even if the
same model can elsewhere serve as a refinement step. Most de novo parsers can't tell from the config
whether such a step ran, so they leave `postprocessing_performed` at its default (`False`) for the
submitter to set in the form. A parser sets it only when the tool's config records the step
unambiguously, and then also fills in `postprocessing_description`.

*Example: InstaNovo.* InstaNovo+ is a diffusion model that can run in two ways:

- **Refining InstaNovo's transformer predictions** (`refine: true` alongside an `instanovo_model`):
  the transformer decodes and InstaNovo+ then refines its output, so this is postprocessing.
  `postprocessing_performed` is `True` and the description reads
  `InstaNovo+ (instanovoplus-v1.1.0) refinement of the InstaNovo transformer predictions`.
- **On its own** (`instanovo diffusion predict`, reported as `decoding_strategy: diffusion sampling`):
  InstaNovo+ is the decoder, so `postprocessing_performed` is `False`, even if the config carries
  `refine: true`.

### AdaNovo
*Parsed parameter file: config.yaml
Example [here](https://github.com/Proteobench/ProteoBench/blob/main/test/params/denovo/adanovo/config.yaml).*

| Parameter                | Parsed value |
|--------------------------|-------------|
| software_name            | AdaNovo (fixed) |
| checkpoint               | Not parsed |
| n_beams                  | Parsed from **n_beams** |
| n_peaks                  | Parsed from **n_peaks** |
| precursor_mass_tolerance | Parsed from **precursor_mass_tol** |
| min_peptide_length       | Parsed from **min_peptide_len** |
| max_peptide_length       | Parsed from **max_length** |
| min_mz / max_mz          | Parsed from **min_mz** / **max_mz** |
| min_intensity            | Parsed from **min_intensity** |
| max_intensity            | Not parsed |
| tokens                   | Joined keys of **residues** |
| min_precursor_charge     | Not parsed |
| max_precursor_charge     | Parsed from **max_charge** |
| remove_precursor_tol     | Parsed from **remove_precursor_tol** |
| isotope_error_range      | Parsed from **isotope_error_range** (stringified) |
| decoding_strategy        | `"greedy search"` if **n_beams** == 1, else `"beam search"` |

### Casanovo
*Parsed parameter file: casanovo.yaml
Example [here](https://github.com/Proteobench/ProteoBench/blob/main/test/params/denovo/casanovo/casanovo.yaml).*

Identical parsing logic to AdaNovo (same config keys: `n_beams`, `n_peaks`, `precursor_mass_tol`, `min_peptide_len`, `max_length`, `min_mz`, `max_mz`, `min_intensity`, `residues`, `max_charge`, `remove_precursor_tol`, `isotope_error_range`), with `software_name` fixed to `"Casanovo"`.

### ContraNovo
*Parsed parameter file: config.yaml
Example [here](https://github.com/Proteobench/ProteoBench/blob/main/test/params/denovo/contranovo/config.yaml).*

Same parsing logic as Casanovo/AdaNovo, with `software_name` fixed to `"ContraNovo"`, **except `min_peptide_length` is not parsed** (the `min_peptide_len` config key is not read by this parser, unlike AdaNovo/Casanovo).

### DeepNovo
*Not implemented.* `deepnovo.py`'s `extract_params()` is a stub (`pass`, no body) and returns `None`. Selecting DeepNovo as the input format would fail downstream since no `ProteoBenchParameters` object is produced.

### FragPipe (FragNovo)
*Parsed parameter file: fragpipe.workflow (FragPipe 25 and later)
Example [here](https://github.com/Proteobench/ProteoBench/blob/main/test/params/denovo/fragnovo/fragpipe_v25_FragNovo.workflow).*

FragNovo settings are stored in the workflow under the `fragnovo.` prefix. A warning is logged if
**fragnovo.run-fragnovo** is not true.

| Parameter                | Parsed value |
|--------------------------|-------------|
| software_name            | FragPipe (FragNovo) (fixed) |
| software_version         | FragPipe version, parsed as in the FragPipe section |
| checkpoint               | `FragNovo <version> (<model> model, <weights>)`: the version from the **# FragNovo version** comment line, the model from **fragnovo.model**, and the weights from the selected source: `built-in weights` (**fragnovo.source-built-in**), `LoRA weights fine-tuned on this run's PSMs` (**fragnovo.source-fine-tuning**), `LoRA weights from an earlier fine-tuning run` with the file name from **fragnovo.lora-weights-path** (**fragnovo.source-lora-weights**), or `LoRA fine-tuning only, no prediction` (**fragnovo.source-fine-tuning-only**). E.g. `FragNovo 0.10.0 (DDA model, built-in weights)` |
| n_beams                  | Not parsed |
| n_peaks                  | Not parsed |
| precursor_mass_tolerance | Parsed from **fragnovo.precursor-mass-tol** (in ppm, written without the unit) |
| min_peptide_length       | Parsed from **msfragger.digest_min_length**: FragPipe gives FragNovo MSFragger's peptide length range |
| max_peptide_length       | Parsed from **msfragger.digest_max_length** |
| min_mz / max_mz          | Not parsed |
| min_intensity            | Not parsed |
| max_intensity            | Not parsed |
| tokens                   | Not parsed |
| min_precursor_charge     | Not parsed |
| max_precursor_charge     | Not parsed |
| remove_precursor_tol     | Not parsed |
| isotope_error_range      | `[min, max]` from **fragnovo.isotope-error-min** and **fragnovo.isotope-error-max**, e.g. `[0, 1]` |
| decoding_strategy        | Not parsed |

### InstaNovo
*Parsed parameter file: the inference config (config.yaml).
Examples: [v1.2.2 with InstaNovo+ refinement](https://github.com/Proteobench/ProteoBench/blob/main/test/params/denovo/instanovo/config_v1_2_2.yaml),
[v1.2.2 InstaNovo+ only](https://github.com/Proteobench/ProteoBench/blob/main/test/params/denovo/instanovo/config_v1_2_2_diffusion_only.yaml),
[older flat config](https://github.com/Proteobench/ProteoBench/blob/main/test/params/denovo/instanovo/config.yaml).*

Where several keys are listed, the first one present in the config is used. A field whose keys are
all absent is left empty.

| Parameter                | Parsed value |
|--------------------------|-------------|
| software_name            | InstaNovo (fixed) |
| software_version         | Parsed from **software_version** or **instanovo_version**; falls back to `1.2.2` when neither is present |
| checkpoint               | Parsed from **instanovo_model** (or **model_path**, **model**). With InstaNovo+ refinement (**refine** set and an **instanovo_plus_model** named) both checkpoints are reported, e.g. `instanovo-v1.2.0; instanovoplus-v1.1.0`. With an ensemble (**ensemble_models** listing further checkpoints) every checkpoint is reported in the base model's place, joined by a plus sign with a space on each side, e.g. `instanovo-v1.3.0 + instanovo-v1.3.0-seed101 + instanovo-v1.3.0-seed103; instanovoplus-v1.3.0-alpha`. InstaNovo+ run on its own reports **instanovo_plus_model** |
| n_beams                  | Parsed from **num_beams** or **n_beams** |
| n_peaks                  | Parsed from **n_peaks** |
| precursor_mass_tolerance | Parsed from **precursor_mass_tol** or **precursor_mass_tolerance** (as written, without a unit); otherwise from **filter_precursor_ppm**, with the unit added (e.g. `20 ppm`) |
| min_peptide_length       | Parsed from **min_peptide_len** or **min_length** |
| max_peptide_length       | Parsed from **max_length** |
| min_mz / max_mz          | Parsed from **min_mz** / **max_mz** |
| min_intensity            | Parsed from **min_intensity** |
| max_intensity            | Not parsed |
| tokens                   | Joined keys of **residues**. Not taken from **residue_remapping**, whose keys are input spellings that get rewritten, not model tokens; left empty when the config has no **residues** |
| min_precursor_charge     | Not parsed |
| max_precursor_charge     | Parsed from **max_charge** |
| remove_precursor_tol     | Parsed from **remove_precursor_tol** |
| isotope_error_range      | Parsed from **isotope_error_range** (stringified) |
| postprocessing_performed | `True` if **refine** is set and an **instanovo_model** ran; see *Postprocessing* under [De novo sequencing tools](#de-novo-sequencing-tools) |
| postprocessing_description | Names the **instanovo_plus_model** used for refinement |
| decoding_strategy        | Checked in this order: `diffusion sampling` for InstaNovo+ run on its own (**diffusion_only** set, or only an **instanovo_plus_model** named); `knapsack beam search` if **use_knapsack** is set; `greedy search` if the number of beams is 1; `beam search` for any other number of beams; otherwise from **decoding** (`greedy` or `beam`) |

### Pi-HelixNovo
*Parsed parameter file: config.yaml
Example [here](https://github.com/Proteobench/ProteoBench/blob/main/test/params/denovo/pihelixnovo/config.yaml).*

Same config keys as AdaNovo (`n_beams`, `n_peaks`, `precursor_mass_tol`, `max_length`, `min_mz`, `max_mz`, `min_intensity`, `residues`, `max_charge`, `remove_precursor_tol`, `isotope_error_range`), with `software_name` fixed to `"Pi-HelixNovo"`. **`min_peptide_length` is not parsed** (the corresponding line is commented out in the parser). `decoding_strategy` is `"greedy search"` if the config's **decoding** field is `"greedy"`, else `"greedy search"` if **n_beams** == 1, else `"beam search"`.

### Pi-PrimeNovo
*Parsed parameter file: config.yaml
Example [here](https://github.com/Proteobench/ProteoBench/blob/main/test/params/denovo/piprimenovo/config.yaml).*

Same config keys as AdaNovo except `checkpoint` is parsed from **load_file_name**, and **`min_peptide_length` is not parsed** (commented out). `decoding_strategy` additionally reports mass-controlled decoding: if **PMC_enable** is true, appends `" + PMC [{mass_control_tol} Da]"` to `"beam search"`/`"greedy search"` depending on **n_beams**.

### PointNovo
*Not implemented.* `pointnovo.py`'s `extract_params()` is a stub (`pass`, no body) and returns `None`. Selecting PointNovo as the input format would fail downstream since no `ProteoBenchParameters` object is produced.
