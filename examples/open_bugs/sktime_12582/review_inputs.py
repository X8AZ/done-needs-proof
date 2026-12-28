"""The second reviewer's inputs for sktime issue 12582, none of them in reproduce.py or in the new test.

Run it the same way as reproduce.py: python check_patch.py review_inputs.py
Needs no download. Exit 0 = every input agrees with the data, 1 = at least one does not. Lines with "note" do not count.
"""

import sys

import pandas as pd
import sktime
from sktime.datasets import load_macroeconomic
from sktime.datasets.forecasting import Longley, Macroeconomic, Solar, USChange
from sktime.datasets.forecasting.monash._tags import DATASET_TAGS
from sktime.registry import all_estimators

ok = True


def check(label, tag, data):
    """Compare a tag with the number of columns in the data."""
    global ok
    columns = 1 if isinstance(data, pd.Series) else data.shape[1]
    ok &= tag == columns
    print(f"{'ok  ' if tag == columns else 'FAIL'} {label}: says {tag}, columns {columns}")


y = load_macroeconomic()


def in_docstring(obj):
    """Return the number after 'Dimensionality: multivariate,' in a docstring."""
    line = next(x for x in obj.__doc__.splitlines() if "Dimensionality" in x)
    return int(line.split(",")[1])


# Macroeconomic, by the other ways a user can reach the number
check("1 class tag, no instance", Macroeconomic.get_class_tag("n_dimensions"), y)
check("2 tag of a clone", Macroeconomic().clone().get_tag("n_dimensions"), y)
found = dict(all_estimators("dataset_forecasting", return_tags="n_dimensions", as_dataframe=True)[["name", "n_dimensions"]].values)
check("3 registry lookup", found["Macroeconomic"], y)
check("4 load() without arguments", Macroeconomic().get_tag("n_dimensions"), Macroeconomic().load()[1])
check("5 load('X', 'y')", Macroeconomic().get_tag("n_dimensions"), Macroeconomic().load("X", "y")[1])
check("6 docstring of the class", in_docstring(Macroeconomic), y)
check("7 docstring of the loader", in_docstring(load_macroeconomic), y)
twice = Macroeconomic()
twice.load("y")
check("8 second load of one instance", twice.get_tag("n_dimensions"), twice.load("y"))

# Neighbours: parameters that the project's test cases leave out
for name in ("Consumption", "Production", "Savings", "Unemployment"):
    check(f"9 USChange(y_name={name!r})", USChange(name).get_tag("n_dimensions"), USChange(name).load("y"))
check("10 Longley() default", Longley().get_tag("n_dimensions"), Longley().load("y"))
stored = {"api_version": None}
check("11 Solar(api_version=None), stored sample", Solar(**stored).get_tag("n_dimensions"), Solar(**stored).load("y"))

# Not counted: found on the way, the same before and after the patch
stored["return_full_df"] = True
solar = Solar(**stored)
print(f"note Solar(api_version=None, return_full_df=True): says {solar.get_tag('n_dimensions')}, y is a {type(solar.load('y')).__name__}")
odd = [k for k, v in DATASET_TAGS.items() if not v["is_univariate"] and v.get("n_dimensions", 1) == 1]
print(f"note ForecastingData names tagged is_univariate=False with n_dimensions 1: {len(odd)} of {len(DATASET_TAGS)}")

print("sktime from", sktime.__file__)
sys.exit(0 if ok else 1)
