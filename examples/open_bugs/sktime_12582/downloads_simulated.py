"""The new test on the three cases that need a download, with the download replaced by small made-up data.

The made-up data (simulated_solar.csv, and two rows below) has the columns the loaders ask the servers for.
It says nothing about what the servers send today.
The column names of the solar answer are an assumption, taken from the names the loader itself uses.
"""

import io
import sys
from pathlib import Path
from unittest import mock

import numpy as np
import pandas as pd
from sktime.datasets._single_problem_loaders import load_solar  # noqa: F401  (import before pandas is patched)
from sktime.datasets.forecasting import ForecastingData, Solar

ok = True


def check(name, dataset):
    """Compare the tag with the number of columns."""
    global ok
    y = dataset.load("y")
    columns = 1 if isinstance(y, pd.Series) else y.shape[1]
    tag = dataset.get_tag("n_dimensions")
    ok &= columns == tag
    print(f"{'ok  ' if columns == tag else 'FAIL'} {name}: n_dimensions tag {tag}, columns {columns}")


real_read_csv = pd.read_csv
answer = Path(__file__).with_name("simulated_solar.csv").read_text()


def read_csv(source, *args, **kwargs):
    """Answer the web address with made-up rows, read local files as usual."""
    if str(source).startswith("https://"):
        source = io.StringIO(answer)
    return real_read_csv(source, *args, **kwargs)


with mock.patch("pandas.read_csv", read_csv):
    for params in Solar.get_test_params():
        check(f"Solar(return_full_df={params['return_full_df']})", Solar(**params))

rows = pd.DataFrame(
    {
        "series_name": ["a", "b"],
        "start_timestamp": pd.to_datetime(["2000-01-01", "2000-01-01"]),
        "series_value": [np.array([1.0, 2.0]), np.array([3.0, 4.0])],
    }
)
for params in ForecastingData.get_test_params():
    dataset = ForecastingData(**params)

    def loader(name):
        """Stand in for load_forecastingdata."""
        return rows, {"frequency": "yearly"}

    dataset.loader_func = loader
    check(f"ForecastingData({params['name']})", dataset)

sys.exit(0 if ok else 1)
