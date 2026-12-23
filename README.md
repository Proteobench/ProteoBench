<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/Proteobench/ProteoBench/main/img/proteobench-logo-horizontal-inverted.svg">
    <img alt="ProteoBench" src="https://raw.githubusercontent.com/Proteobench/ProteoBench/main/img/proteobench-logo-horizontal.svg" width="480">
  </picture>
</p>

<p align="center">
  <b>Community-curated benchmarks for proteomics data analysis workflows</b>
</p>

<p align="center">
  <a href="https://pypi.org/project/proteobench/"><img alt="PyPI version" src="https://img.shields.io/pypi/v/proteobench"></a>
  <a href="https://pypi.org/project/proteobench/"><img alt="Python versions" src="https://img.shields.io/pypi/pyversions/proteobench"></a>
  <a href="https://github.com/Proteobench/ProteoBench/actions/workflows/python-package.yml"><img alt="Tests" src="https://github.com/Proteobench/ProteoBench/actions/workflows/python-package.yml/badge.svg"></a>
  <a href="https://proteobench.readthedocs.io/en/latest/"><img alt="Documentation" src="https://readthedocs.org/projects/proteobench/badge/?version=latest"></a>
  <a href="https://github.com/Proteobench/ProteoBench/blob/main/LICENSE"><img alt="License: Apache 2.0" src="https://img.shields.io/badge/license-Apache%202.0-blue"></a>
  <a href="https://doi.org/10.64898/2025.12.09.692895"><img alt="bioRxiv preprint" src="https://img.shields.io/badge/bioRxiv-10.64898%2F2025.12.09.692895-b31b1b"></a>
</p>

<p align="center">
  <a href="https://proteobench.cubimed.rub.de/"><b>Web app</b></a> ·
  <a href="https://proteobench.readthedocs.io/en/latest/"><b>Documentation</b></a> ·
  <a href="https://doi.org/10.64898/2025.12.09.692895"><b>Preprint</b></a> ·
  <a href="https://proteobench.readthedocs.io/en/latest/contributing/"><b>Contribute</b></a>
</p>

---

## What is ProteoBench?

ProteoBench is an open, community-curated platform for comparing proteomics data analysis workflows.
Each benchmark module provides a public dataset with a known ground truth. You process it with your
tool and settings of choice, upload the output, and immediately see how your workflow compares to
everything the community has submitted so far.

<table align="center">
  <tr>
    <td align="center" width="25%"><img src="https://raw.githubusercontent.com/Proteobench/ProteoBench/main/img/icons/workflow-run.svg" width="64" alt=""><br><b>Run</b><br>Process a public benchmark dataset with your workflow</td>
    <td align="center" width="25%"><img src="https://raw.githubusercontent.com/Proteobench/ProteoBench/main/img/icons/web-interface.svg" width="64" alt=""><br><b>Upload</b><br>Upload the output to the web app, privately</td>
    <td align="center" width="25%"><img src="https://raw.githubusercontent.com/Proteobench/ProteoBench/main/img/icons/scatter-plot.svg" width="64" alt=""><br><b>Compare</b><br>Explore metrics and plots against public results</td>
    <td align="center" width="25%"><img src="https://raw.githubusercontent.com/Proteobench/ProteoBench/main/img/icons/collaborate.svg" width="64" alt=""><br><b>Share</b><br>Submit your result so others can learn from it</td>
  </tr>
</table>

<!-- TODO: add a screenshot or GIF of the web app's main results plot here -->

New here? Follow [your first submission](https://proteobench.readthedocs.io/en/latest/your-first-submission/).

## Use it locally

The benchmarking pipeline is available as a Python package:

```bash
pip install proteobench
```

To run the web app on your own machine, from a clone of this repository:

```bash
pip install -e '.[web]'
cd webinterface && streamlit run Home.py
```

See [Using ProteoBench locally](https://proteobench.readthedocs.io/en/latest/contributing/local-usage/)
for a step-by-step walkthrough.

## Contributing

ProteoBench grows through its community. You can contribute by
[submitting benchmark results](https://proteobench.readthedocs.io/en/latest/your-first-submission/),
[proposing a new module](https://proteobench.readthedocs.io/en/latest/contributing/propose-a-module/),
or [contributing code](https://proteobench.readthedocs.io/en/latest/contributing/).
See also [CONTRIBUTING.md](https://github.com/Proteobench/ProteoBench/blob/main/CONTRIBUTING.md) and our [Code of Conduct](https://github.com/Proteobench/ProteoBench/blob/main/CODE_OF_CONDUCT.md).

## Citation

If you use ProteoBench in your work, please cite our preprint:

> Devreese R., Jachmann C., Van Puyvelde B., *et al.* ProteoBench: the community-curated platform for
> comparing proteomics data analysis workflows. *bioRxiv* (2025).
> [doi:10.64898/2025.12.09.692895](https://doi.org/10.64898/2025.12.09.692895)

<details>
<summary>BibTeX</summary>

```bibtex
@article{devreese2025proteobench,
  title   = {ProteoBench: the community-curated platform for comparing proteomics data analysis workflows},
  author  = {Devreese, Robbe and Jachmann, Caroline and Van Puyvelde, Bart and Anagho-Mattanovich, Holda A. and Wolski, Witold E. and Webel, Henry and Anagho-Mattanovich, Matthias and Bittremieux, Wout and Chaoui, Karima and Chiva, Cristina and Claeys, Tine and Castaneda Cortes, Hector Mauricio and Devos, Simon and Dhaenens, Maarten and Doncheva, Nadezhda T. and Dorfer, Viktoria and Eisenacher, Martin and Gabriels, Ralf and Giai Gianetto, Quentin and Hollenstein, David M. and Jensen, Lars Juhl and Kasalica, Vedran and Langella, Olivier and Lennartsson, Caroline and Lux, Dominik and Martens, Lennart and Matondo, Mariette and Mendes Maia, Teresa and Mouton-Barbosa, Emmanuelle and Nameni, Alireza and Nielsen, Michael Lund and Olsen, Jesper Velgaard and Palmblad, Magnus and Panse, Christian and Perez-Riverol, Yasset and Pominova, Marina and Ryk{\ae}r, Martin and Sabid{\'o}, Eduard and Schessner, Julia and Schneider, Martin and Schw{\"a}mmle, Veit and Staes, An and Strauss, Maximilian T. and Van Den Bossche, Tim and Van Puyenbroeck, Sam and Velghe, Kevin and Zhang, Runxuan and Uszkoreit, Julian and Bouwmeester, Robbin and Locard-Paulet, Marie},
  journal = {bioRxiv},
  year    = {2025},
  doi     = {10.64898/2025.12.09.692895},
  url     = {https://www.biorxiv.org/content/10.64898/2025.12.09.692895v2}
}
```

</details>

---

<p align="center">
  ProteoBench is an initiative of <a href="https://eubic-ms.org/">EuBIC-MS</a> ·
  <a href="mailto:proteobench@eubic-ms.org">proteobench@eubic-ms.org</a> ·
  Licensed under <a href="https://github.com/Proteobench/ProteoBench/blob/main/LICENSE">Apache 2.0</a>
</p>
