# Parameter homogenization

When adding a new parameter parser to ProteoBench, all extracted parameters must be
**homogenized** to a canonical format before being stored. This ensures that the same setting (e.g.
"Carbamidomethylation on cysteine") is represented identically regardless of which software tool
produced it — without homogenization, filtering and comparison across tools wouldn't work.

This page documents the canonical formats and the reusable helpers available for each parameter
type.

## Modifications

### Target format (ProForma-like)

All modifications must be converted to a **ProForma-like** notation:

```
Residue[ModificationName]
```

Multiple modifications are separated by `, ` (comma-space).

| Raw input (examples) | Canonical output |
|---|---|
| `Carbamidomethyl (C)` | `C[Carbamidomethyl]` |
| `Oxidation (M)` | `M[Oxidation]` |
| `Phospho (STY)` | `S[Phospho], T[Phospho], Y[Phospho]` |
| `Acetyl (Protein N-term)` | `Protein N-term[Acetyl]` |
| `Acetyl (N-term)`, `Acetyl (Any N-term)` | `N-term[Acetyl]` |
| `Gln->pyro-Glu (Any N-term Q)`, `Gln->pyro-Glu@Q^Any_N-term` | `N-term Q[Gln->pyro-Glu]` |
| `57.02146@C` | `C[Carbamidomethyl]` |
| `Oxidation on M` | `M[Oxidation]` |
| `Oxidation of M` | `M[Oxidation]` |
| `Oxidation@M` | `M[Oxidation]` |

**Terminal modifications** use these residue prefixes:

| Prefix | Meaning |
|---|---|
| `N-term` | Peptide N-terminus, or when no distinction is made |
| `C-term` | Peptide C-terminus, or when no distinction is made |
| `Protein N-term` | Protein N-terminus |
| `Protein C-term` | Protein C-terminus |

A modification on a specific residue at a terminus is written `N-term Q[Gln->pyro-Glu]`.

### Modification names come from the parse-settings TOML

Use the same names as the result parser, so a parameter file and its results name a modification
the same way. The result parser names modifications with the `[modifications_parser]`
`modification_dict` of the tool's parse-settings TOML; the parameter parser reads that dict too,
with the helpers in `proteobench/io/params/__init__.py`:

```python
from proteobench.io.params import format_modification, load_modification_dict, lookup_modification_name

MODIFICATION_DICT = load_modification_dict("Quant/lfq/DDA/ion/QExactive/parse_settings_<tool>.toml")

name = lookup_modification_name(57.021464, MODIFICATION_DICT, residue="C")  # mass-keyed dicts
format_modification("STY", "Phospho")  # "S[Phospho], T[Phospho], Y[Phospho]"
```

Names are UniMod-style and shared across tools.
`lookup_modification_name` matches each key at its written precision (minimum 0.001 Da, at most
0.02 Da) and returns the closest key; a residue-specific key such as `"-17.026548@C"` wins when the
residue matches. Only keep a small dict in the parser for names that never appear in the results
(e.g. MSAID, X!Tandem's compomics names, the X!Tandem "quick" options).

### Choosing a homogenization approach

Different tools use different notation styles. Pick the approach matching your tool's raw format.

**1. MaxQuant-style: `ModName (Residues)`** — MaxQuant, Spectronaut, Proline, quantms, MSAID,
MSAngel (Mascot mode).

```python
from proteobench.io.params.maxquant import _homogenize_mods

params.fixed_mods = _homogenize_mods(raw_fixed_mods_string)
params.variable_mods = _homogenize_mods(raw_variable_mods_string)
```

Multi-letter residues like `STY` are expanded to one entry per amino acid, and terminal qualifiers
(`N-term`, `Protein N-term`, etc.) are recognized automatically; Proline's `Any N-term`/`Any C-term`
become `N-term`/`C-term`. The name is looked up as `(<raw mod, lowercased>)` in the MaxQuant TOML's
`modification_dict`; pass `modification_dict=` to use another tool's (Spectronaut and MSAID do).
Modifications without a residue suffix get one from `DEFAULT_RESIDUE` (`Cys-Cys` → `C[Disulfide]`).
The default separator is `,`; pass `sep="; "` for tools using semicolons.

**2. MetaMorpheus-style: `ModName on Residue`** — MetaMorpheus. Use `_homogenize_mod` from
`metamorpheus.py`. Names are looked up as `[<category>:<mod>]` in the MetaMorpheus TOML.
Modifications that mzLib restricts to a terminus are listed in `TERMINAL_MODS`
(`Acetylation on X` → `Protein N-term[Acetyl]`).

**3. X!Tandem-style: `ModName of Residue`** — MSAngel (X!Tandem mode), WOMBAT-P.

```python
from proteobench.io.params.msangel import _homogenize_mod_xtandem

params.fixed_mods = ", ".join(_homogenize_mod_xtandem(m) for m in raw_list)
```

**4. AlphaDIA-style: `ModName@Site`** — AlphaDIA. Use `homogenize_modification_string()` from
`alphadia.py`: `Acetyl@Protein_N-term` → `Protein N-term[Acetyl]`,
`Gln->pyro-Glu@Q^Any_N-term` → `N-term Q[Gln->pyro-Glu]`.

**5. Mass-shift based** — MSFragger/FragPipe, Sage, i2MassChroQ, PEAKS (fallback). Look the name up
with `lookup_modification_name(mass, MODIFICATION_DICT, residue=...)` against the tool's TOML; see
`fragger.py` and `sage.py`. For unknown masses, fall back to the mass value as the name
(e.g. `K[4.025107]`).

**6. Codes** — AlphaPept names a modification by its code prefix (`ox` in `oxM`), looked up in the
AlphaPept TOML; PEAKS looks names up first by PEAKS name, then by mass.

## Enzyme names

Handled centrally by `_ENZYME_MAP` in `proteobench/io/params/__init__.py`, applied automatically
when `params.fill_none()` or `normalize_dataframe_columns()` is called. If your tool uses a
non-standard enzyme name, add a lowercase mapping:

```python
_ENZYME_MAP = {
    "trypsin": "Trypsin",
    "trypsin/p": "Trypsin/P",
    "stricttrypsin": "Trypsin/P",
    "lys-c": "Lys-C",
    # ... add new mappings here (keys must be lowercase)
}
```

Individual parsers don't need to normalize enzyme names themselves, though doing so is harmless.

## Mass tolerances

Format as bracket-enclosed ranges with units:

```
[-10 ppm, 10 ppm]
[-0.02 Da, 0.02 Da]
```

If the tool uses automatic calibration (e.g. DIA-NN, Spectronaut), store `"Dynamic"` or `"0"` —
these are normalized to `"Automatic calibration"`.

## Integer parameters

Store these as **integers** (or `None` if unavailable): `allowed_miscleavages`,
`min_peptide_length`, `max_peptide_length`, `max_mods`, `min_precursor_charge`,
`max_precursor_charge`. Convert string values with `int()` in your parser; the central
normalization also coerces via `pd.to_numeric()`, but storing as integers from the start is best
practice.

## Boolean parameters

`enable_match_between_runs` and `semi_enzymatic` should be Python `bool` values (`True`/`False`),
not strings.

## FDR values

Store as **decimals between 0 and 1** (e.g. `0.01` for 1%); divide by 100 if the tool reports
percentages. The central normalization in `__init__.py` also handles this: values ≥ 1 are
automatically divided by 100.

## Missing values

If a parameter isn't available, set it to `None`. `params.fill_none()` replaces sentinel strings
like `"not specified"`, `"N/A"`, `"None"`, and `""` with proper `None`/`NaN` values.

## Checklist for new parsers

1. Create `proteobench/io/params/<toolname>.py`.
2. Implement `extract_params()` returning a `ProteoBenchParameters` object.
3. Homogenize modifications using one of the approaches above, taking names from the tool's
   parse-settings TOML `modification_dict` where possible.
4. Format tolerances as `[-value unit, value unit]`.
5. Store FDR as a decimal (0–1).
6. Add any new enzyme names to `_ENZYME_MAP` in `__init__.py`.
7. Call `params.fill_none()` before returning.
8. Add test data files and expected output CSVs in `test/params/`.
9. Run existing tests to verify nothing else broke.

If you notice anything wrong with the current parsing approaches, open an issue on
[GitHub](https://github.com/Proteobench/ProteoBench/issues).
