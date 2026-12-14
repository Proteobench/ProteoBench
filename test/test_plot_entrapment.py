import pandas as pd

from proteobench.plotting.plot_generator_entrapment import EntrapmentPlotGenerator


def test_alphadia_marker_does_not_conflict_with_verdict_symbols():
    result_df = pd.DataFrame(
        {
            "software_name": ["AlphaDIA"],
            "software_version": ["1.0"],
            "lower_bound_FDP": [0.01],
            "paired_FDP": [0.02],
            "nr_id_features": [100],
            "category_paired": ["inconclusive"],
        }
    )

    fig = EntrapmentPlotGenerator().plot_main_metric(result_df, colorblind_mode=True)

    alphadia_trace = next(trace for trace in fig.data if trace.name == "AlphaDIA")
    assert alphadia_trace.marker.symbol == ("hexagon2",)
