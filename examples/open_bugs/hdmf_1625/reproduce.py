"""hdmf-dev/hdmf issue 1625: a negative index into a ragged column fails for the first row.

The lookups of the report. Run with any Python that has hdmf installed. Exit 0 = the bug is gone, exit 1 = the bug is there.
"""

import sys

import hdmf
from hdmf.common import DynamicTable


def make_table(n_rows):
    table = DynamicTable(name="t", description="d")
    table.add_column("x", "ragged column", index=True)
    for i in range(n_rows):
        table.add_row(x=list(range(i + 1)))
    return table


failed = False
for label, lookup, expected in (
    ('make_table(2)["x"][-1]', lambda: make_table(2)["x"][-1], [0, 1]),
    ('make_table(1)["x"][-1]', lambda: make_table(1)["x"][-1], [0]),
    ('make_table(2)["x"][-2]', lambda: make_table(2)["x"][-2], [0]),
    ('make_table(1)[-1]', lambda: make_table(1)[-1]["x"].iloc[0], [0]),
    ('make_table(2)["x"][-3]', lambda: make_table(2)["x"][-3], IndexError),  # there is no such row
):
    try:
        result = lookup()
        ok = result == expected
    except IndexError as e:
        result = f"IndexError: {e}"
        ok = expected is IndexError
    failed |= not ok
    print(f"{'ok  ' if ok else 'FAIL'} {label} -> {result}")
print("hdmf from", hdmf.__file__)
sys.exit(1 if failed else 0)
