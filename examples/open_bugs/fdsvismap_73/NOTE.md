# fdsvismap #73: the two visibility answers disagree

**Check it** (needs `uv`, `git` and github.com; under a minute):

    uv run --no-project --python 3.13 --with fdsreader==1.14.0 --with numpy==2.6.0 --with matplotlib==3.11.2 --with scikit-image==0.26.0 --with tqdm==4.70.2 python check_patch.py

It fetches `main` (`aabacebe890d`), runs the report's two synthetic scenes, applies `patch.diff` and runs them again.

| Scene from the report | `sign_is_visible` | `get_visibility_to_sign` before | After |
|---|---|---|---|
| Maps at 0 and 10 s, asked at 4 s, sign 10 m away | True | **3 m**, too short | 30 m |
| `min_vis` = 13 m, visibility 10 m, sign 5 m away | False | **10 m**, enough | 0 m |

**More scenes** (the same command with `--more`; it took about 2.5 minutes on a busy machine): drifting made-up smoke, a
wall and three signs, asked at cell centres. The two disagree on 658 of 58,500 answers before the patch and on none after.
Values at the time points and past the last one are identical before and after when `min_vis` is 0, the default.

**The project's own tests** (`pytest`, all of `tests/`): 50 passed, 14 failed, 40 errors before; 58 passed, the same 14
failed and 40 errors after. No test changed outcome. The eight extra are the cases of two new tests; two of them fail
without the fix. `python compare.py` recounts this from `outcomes.json`.

The 54 that do not pass need the `room_fire` FDS data, which is in Git LFS and could not be downloaded here.
**Please run the suite with that data before merging.**

## Cause and change

`sign_is_visible` uses the map of the closest computed time point, with `min_vis` applied. `get_visibility_to_sign` took
the smoke at the exact time and ignored `min_vis`. It now rounds a time in the computed range to the same time point, and
returns 0 below `min_vis`. That is five lines in `FDSVisMap.py`, plus its docstring, a sentence in `description.rst` and
the tests.

## Three things to decide

- **Times past the computed range are not aligned.** The report also expects both to accept the same times. After the
  patch, `sign_is_visible` still raises there and `get_visibility_to_sign` still answers. Your own
  `test_visibility_to_sign` asks at 500 s with maps up to 450 s, so raising would break it. To align them, call
  `self._check_time_in_computed_range(time)` first and change the time in that test.
- **Returning 0 below `min_vis` changes documented behaviour.** `description.rst` said the method returns the plain
  visibility. A user who sets `min_vis` and wants the metres loses them. If you prefer the old meaning, drop the last
  line of the fix and its text; the time fix works without it.
- **Between time points the value is now that of the closest one.** With maps every 50 s it can be up to 25 s off the
  requested time. Users who relied on the exact time will see other numbers.

## What this does not show

- The report's `room_fire` case (25 of 4,875 answers disagree) was not run, before or after.
- "Agree" means visibility at least the distance, at cell centres. Elsewhere the distance is from the point and the map
  uses the cell centre, so they can still differ. They also differ exactly at a sign when the visibility there is below
  `min_vis`: 0 m reaches a sign 0 m away, but the map says no.
- `get_sign_vismap` and `get_local_visibility` still use the exact time.
- Separate and not fixed: in a uniform scene computed with `t_max`, `sign_is_visible` past that time raises `IndexError`.
- One platform, Python 3.13, newest packages. The issue was read through a page-reading model, not word for word.
- Open pull request 86 may touch related code. It was deliberately not read.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6) wrote the patch, the tests and this note. No person has reviewed them, and nothing has been sent
to the project.

The repository has no contributing guide and no rule on AI-written patches. Its README asks for `uv run pre-commit run
--all-files` and `uv run pytest`. **Not done in full here**: `ruff` and `mypy` with the project's settings report nothing,
in newer versions than the pinned ones, but `pre-commit` itself was not run, and the LFS tests still have to be.
