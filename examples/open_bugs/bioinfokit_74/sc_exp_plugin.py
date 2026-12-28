"""pytest plugin: serve one table from a local copy, because the tests' own host was blocked on our machine.

The table comes from the repository behind that same site:
    curl -o df_sc.csv https://raw.githubusercontent.com/reneshbedre/reneshbedre.github.io/master/assets/posts/gexp/df_sc.csv
    SC_EXP_CSV=$PWD/df_sc.csv PYTHONPATH=.:FOLDER_OF_THIS_FILE python -m pytest -p sc_exp_plugin
"""

import os

import pandas as pd

URL = "https://reneshbedre.github.io/assets/posts/gexp/df_sc.csv"
real = pd.read_csv
pd.read_csv = lambda f, *a, **k: real(os.environ["SC_EXP_CSV"] if isinstance(f, str) and f == URL else f, *a, **k)
