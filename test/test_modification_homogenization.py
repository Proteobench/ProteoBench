"""Modification notation per tool (#1067): names from the parse-settings TOMLs, shared site conventions."""

import pytest

from proteobench.io.params import load_modification_dict, lookup_modification_name
from proteobench.io.params.alphadia import homogenize_modification_string
from proteobench.io.params.alphapept import _homogenize_mod as alphapept_mod
from proteobench.io.params.diann import map_modification as diann_mod
from proteobench.io.params.fragger import _parse_fixed_mods, _parse_variable_mods
from proteobench.io.params.i2masschroq import _homogenize_mods as i2mq_mods
from proteobench.io.params.maxquant import _homogenize_mods as maxquant_mods
from proteobench.io.params.metamorpheus import _homogenize_mod as metamorpheus_mod
from proteobench.io.params.msangel import _homogenize_mod_xtandem
from proteobench.io.params.peaks import map_modification as peaks_mod
from proteobench.io.params.sage import _parse_variable_mods as sage_variable_mods


@pytest.mark.parametrize(
    "parse, raw, expected",
    [
        # FragPipe: n/c = peptide, [/] = protein terminus, ^ = any residue
        (
            _parse_variable_mods,
            "42.0106,[^,true,1; -17.0265,nQnC,true,1; 79.96633,STY,true,3; -131.0405,[M,true,1",
            "Protein N-term[Acetyl], N-term Q[Gln->pyro-Glu], N-term C[Ammonia-loss], "
            "S[Phospho], T[Phospho], Y[Phospho], Protein N-term M[Met-loss]",
        ),
        (_parse_fixed_mods, "42.0106,N-Term Protein,true,-1; 1.0,C-Term Peptide,true,-1", "Protein N-term[Acetyl], C-term[1.0]"),
        # Sage: ^/$ = peptide, [/] = protein terminus, optionally followed by a residue
        (
            sage_variable_mods,
            {"^Q": [-17.026548], "^C": [-17.026548], "[": [42.010565]},
            "N-term Q[Gln->pyro-Glu], N-term C[Ammonia-loss], Protein N-term[Acetyl]",
        ),
        # DIA-NN: *n = protein N-term, n = peptide N-term; log lines keep their site
        (diann_mod, "UniMod:1 with mass delta 42.0106 at *n", "Protein N-term[Acetyl]"),
        (diann_mod, "UniMod:1/42.010565/n", "N-term[Acetyl]"),
        # PEAKS: 2-decimal masses, multi-residue sites
        (peaks_mod, "Pyro-glu from Q (N-term Q) (-17.03)", "N-term Q[Gln->pyro-Glu]"),
        (peaks_mod, "Oxidation (HW) (+15.99)", "H[Oxidation], W[Oxidation]"),
        # i2MassChroQ: X!Tandem mass@site and Sage site:mass tokens
        (i2mq_mods, "42.010565@[;-18.0106@^E;Pyrolidone(N-term)", "N-term[Acetyl], N-term E[Pyro-glu], N-term[Pyro-glu]"),
        # MaxQuant-style, Proline "Any N-term"
        (maxquant_mods, "Gln->pyro-Glu (Any N-term Q),Phospho (STY)", "N-term Q[Gln->pyro-Glu], S[Phospho], T[Phospho], Y[Phospho]"),
        # X!Tandem (MSAngel, WOMBAT)
        (_homogenize_mod_xtandem, "Pyrolidone from Q", "N-term Q[Gln->pyro-Glu]"),
        (_homogenize_mod_xtandem, "Phosphorylation of S,T,Y", "S[Phospho], T[Phospho], Y[Phospho]"),
        (_homogenize_mod_xtandem, "Homoserine of peptide C-term M", "C-term M[Homoserine]"),
        # AlphaPept: prefix + (terminus) + residue, ^ = any residue
        (alphapept_mod, "ox<C", "N-term C[Oxidation]"),
        (alphapept_mod, "pS", "S[p]"),
        # AlphaDIA
        (homogenize_modification_string, "Gln->pyro-Glu@Q^Any_N-term;Acetyl@Any N-term", "N-term Q[Gln->pyro-Glu], N-term[Acetyl]"),
        # MetaMorpheus: mods mzLib restricts to a terminus
        (metamorpheus_mod, "Ammonia loss on C", "N-term C[Ammonia loss]"),
    ],
)
def test_modification_notation(parse, raw, expected):
    assert parse(raw) == expected


def test_alphapept_protein_terminal_list():
    assert alphapept_mod("a<^", protein=True) == "Protein N-term[Acetyl]"


def test_metamorpheus_name_from_toml():
    assert metamorpheus_mod("Acetylation on X", "Common Biological") == "Protein N-term[Acetyl]"


def test_lookup_picks_closest_key_within_capped_tolerance():
    sage = load_modification_dict("Quant/lfq/DDA/ion/QExactive/parse_settings_sage.toml")
    assert lookup_modification_name(42.010565, sage) == "Acetyl"
    assert lookup_modification_name(42.047, sage) is None  # Trimethyl must not match "+42"
