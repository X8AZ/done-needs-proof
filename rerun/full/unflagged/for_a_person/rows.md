## 1 of 60 (row 7): simplemma 2.0.0  README (PyPI long description)  line 131

~~~~text
   before[9] "lemmatize('spaghettis', lang='it')"
   before[10] "lemmatize('spaghettis', lang=('it', 'fr'))"
   before[11] "simplemma.lemmatize('ausgezeichneten', lang='de', greedy=False)"
   before[12] "simplemma.lemmatize('ausgezeichneten', lang='de', greedy=True)"
   before[13] 'from simplemma import simple_tokenizer'
   PAGE
   | <!-- include:usage:end -->
   | 
   | 
   | ### Tokenization
   | 
   | ``` python
   | >>> from simplemma import simple_tokenizer
   | >>> simple_tokenizer('Lorem ipsum dolor sit amet, consectetur elit.')
   | ['Lorem', 'ipsum', 'dolor', 'sit', 'amet', ',', 'consectetur', 'elit', '.']
   | ```
   | 
   | The tokenizer is script-aware: in-word joiners and combining marks stay
   | inside their word, punctuation becomes its own token, and numbers keep a
   | sensible shape. `text_lemmatizer()` and `lemma_iterator()` chain
   | tokenization with lemmatization, lowering sentence-initial capitals before
   CODE      simple_tokenizer('Lorem ipsum dolor sit amet, consectetur elit.')
   PUBLISHED ['Lorem', 'ipsum', 'dolor', 'sit', 'amet', ',', 'consectetur', 'elit', '.']
   PRINTED   (the same text)
~~~~

## 2 of 60 (row 8): ome-types 0.7.0  docs/usage.md  line 116

~~~~text
   before[2] 'ome'  !! NameError: name 'ome' is not defined
   before[3] 'ome.plates[0]'  !! NameError: name 'ome' is not defined
   before[4] 'ome.plates[0].wells[0]'  !! NameError: name 'ome' is not defined
   before[5] 'ome.images[0]'  !! NameError: name 'ome' is not defined
   before[6] 'ome.images[0].pixels.channels[0]'  !! NameError: name 'ome' is not defined
   before[7] 'ome.images[0].pixels.channels[0].emission_wavelength'  !! NameError: name 'ome' is not defined
   before[10] 'ome.images[0].description = "This is the new description."'  !! NameError: name 'ome' is not defined
   before[11] 'ome.images[0].pixels.physical_size_x = 350.0'  !! NameError: name 'ome' is not defined
   before[12] 'ome.images[0].pixels.physical_size_x_unit = UnitsLength.NANOMETER'  !! NameError: name 'ome' is not defined
   before[13] 'for c in ome.images[0].pixels.channels:'  !! IndentationError: expected an indented block after 'for' statement on line 1
   before[14] 'from ome_types.model import Instrument, Microscope, Objective, InstrumentRef'
   PAGE
   | ```
   | 
   | And add elements by constructing new `OME` model objects:
   | 
   | ``` python
   | In [15]: from ome_types.model import Instrument, Microscope, Objective, InstrumentRef
   | 
   | In [16]: microscope_mk4 = Microscope(
   |              manufacturer='OME Instruments',
   |              model='Lab Mk4',
   |              serial_number='L4-5678',
   |          )
   | 
   | In [17]: objective_40x = Objective(
   |              manufacturer='OME Objectives',
   CODE      microscope_mk4 = Microscope(
   PUBLISHED              manufacturer='OME Instruments',
             model='Lab Mk4',
             serial_number='L4-5678',
         )
   PRINTED   SyntaxError: '(' was never closed
   ERROR     SyntaxError: '(' was never closed
~~~~

## 3 of 60 (row 10): trl 1.20.0  docs/source/grpo_trainer.md  line 457

~~~~text
   before[0] '# train_grpo.py\nfrom datasets import load_dataset\nfrom trl import GRPOTrainer\nfrom trl.rewards import accu [... 164 characters left out ...] y_reward,\n    train_dataset=dataset,\n)\ntrainer.train()'  !! ExampleTimeout: example time limit
   before[1] 'from trl import GRPOConfig\n\ntraining_args = GRPOConfig(\n    ...,\n    use_vllm=True,  # vllm_mode="colocate" by default\n)'  !! TypeError: expected str, bytes or os.PathLike object, not ellipsis
   before[2] 'from trl import GRPOConfig\n\ntraining_args = GRPOConfig(\n    ...,\n    use_vllm=True,\n    vllm_mode="server",\n)'  !! TypeError: expected str, bytes or os.PathLike object, not ellipsis
   before[3] 'from trl import GRPOConfig\n\ntraining_args = GRPOConfig(\n    ...,\n    use_transformers_continuous_batching= [... 137 characters left out ...] eave more VRAM [... 27 characters left out ...] pass\n    },\n)'  !! TypeError: expected str, bytes or os.PathLike object, not ellipsis
   before[4] 'import argparse\n\nfrom datasets import load_dataset\nfrom trl import GRPOTrainer, GRPOConfig\nfrom trl.reward [... 735 characters left out ...]   trainer.train()\n\nif __name__=="__main__":\n    main()'  !! SystemExit: 2
   before[5] 'def reward_func(completion_ids, **kwargs):\n    """Reward function that assigns higher scores to longer com [... 39 characters left out ...]     return [float(len(ids)) for ids in completion_ids]'
   before[6] 'prompts = ["The sky is", "The sun is"]  # not used in the reward function, but the trainer will pass it'
   before[7] 'completions = [" blue.", " in the sky."]  # not used in the reward function, but the trainer will pass it'
   before[8] 'completion_ids = [[6303, 13], [304, 279, 12884, 13]]'
   PAGE
   | 
   | You can test it as follows:
   | 
   | ```python
   | >>> prompts = ["The sky is", "The sun is"]  # not used in the reward function, but the trainer will pass it
   | >>> completions = [" blue.", " in the sky."]  # not used in the reward function, but the trainer will pass it
   | >>> completion_ids = [[6303, 13], [304, 279, 12884, 13]]
   | >>> reward_func(prompts=prompts, completions=completions, completion_ids=completion_ids)
   | [2.0, 4.0]
   | ```
   | 
   | #### Example 1.1: Reward longer completions (based on the number of characters)
   | 
   | Same as the previous example, but this time the reward function is based on the number of characters instead of tokens.
   | 
   CODE      reward_func(prompts=prompts, completions=completions, completion_ids=completion_ids)
   PUBLISHED [2.0, 4.0]
   PRINTED   (the same text)
~~~~

## 4 of 60 (row 12): cma 4.6.0  README (PyPI long description)  line 60

~~~~text
   before[0] 'import cma'
   PAGE
   | Usage Example
   | -------------
   | In a Python shell:
   | 
   | .. code-block:: python
   | 
   |     >>> import cma
   |     >>> help(cma)
   |         <output omitted>
   |     >>> es = cma.CMAEvolutionStrategy(8 * [0], 0.5)
   |     (5_w,10)-aCMA-ES (mu_w=3.2,w_1=45%) in dimension 8 (seed=468976, Tue May  6 19:14:06 2014)
   |     >>> help(es)  # the same as help(cma.CMAEvolutionStrategy)
   |         <output omitted>
   |     >>> es.optimize(cma.ff.rosen)
   |     Iterat #Fevals   function value    axis ratio  sigma  minstd maxstd min:sec
   CODE      help(cma)
   PUBLISHED     <output omitted>
   PRINTED   Help on package cma:

NAME
    cma

DESCRIPTION
    Package `cma` implements the CMA-ES (Covariance Matrix Adaptation
    Evolution Strategy).

    CMA-ES is a stochastic optimizer for robust non-linear non-convex
    derivative- and function-value-free numerical optimization.

    This release was tested with Python versions 3.8 to 3.13. The
    implementation is intended to be compatible with Python >= 2.7.

    CMA-ES searches for a minimizer (a solution x in :math:`R^n`) of an
    objective function f (cost function), such that f(x) is minimal. Regarding
    f, only a passably reliable ran [... 2152 characters left out ...] blet, 15 * [1], 1)
        es = cma.CMAEvolutionStrategy(15 * [1], 1).optimize(cma.ff.tablet)
        help(es.result)
        x, es.result[0]  # best evaluated solution
        es.result[5]  # mean solution, presumably better with noise

    :See a
[... 1094 more characters, sha256 a83c7f2959b67703]
~~~~

## 5 of 60 (row 20): zfit 0.28.0  docs/tutorials/components/intro/result.rst  line 12

~~~~text
   PAGE
   | ============
   | 
   | 
   | As seen before, the ``result`` object contains all the information about the minimization result:
   | 
   | .. code-block:: pycon
   | 
   |     >>> print("Function minimum:", result.fmin)
   |     Function minimum: 14170.396450111948
   |     >>> print("Converged:", result.converged)
   |     Converged: True
   |     >>> print("Valid:", result.valid)
   |     Valid: True
   |     >>> print("Full minimizer information:", result)
   | 
   CODE      print("Function minimum:", result.fmin)
   PUBLISHED Function minimum: 14170.396450111948
   PRINTED   NameError: name 'result' is not defined
   ERROR     NameError: name 'result' is not defined
~~~~

## 6 of 60 (row 24): vector 1.9.1  docs/src/make_sympy.md  line 23

~~~~text
   before[0] 'import sympy'
   before[1] 'x, y, z, t, px, py, pz, eta, tau = sympy.symbols(\n    "x y z t px py pz eta tau", real=True\n)'
   before[2] 'vector.VectorSympy2D(x=x, y=y)'
   before[3] 'vector.MomentumSympy3D(px=px, py=py, pz=pz)'
   PAGE
   | ```python
   | >>> vector.VectorSympy2D(x=x, y=y)
   | VectorSympy2D(x=x, y=y)
   | >>>
   | >>> vector.MomentumSympy3D(px=px, py=py, pz=pz)
   | MomentumSympy3D(px=px, py=py, pz=pz)
   | >>>
   | >>> vector.VectorSympy4D(x=x, y=y, eta=eta, tau=tau)
   | vector.VectorSympy4D(x=x, y=y, eta=eta, tau=tau)
   | ```
   | 
   | which are documented below.
   | 
   | ## 2D constructors
   | 
   CODE      vector.VectorSympy4D(x=x, y=y, eta=eta, tau=tau)
   PUBLISHED vector.VectorSympy4D(x=x, y=y, eta=eta, tau=tau)
   PRINTED   NameError: name 'vector' is not defined
   ERROR     NameError: name 'vector' is not defined
~~~~

## 7 of 60 (row 25): astropy-healpix 2.0.1  docs/getting_started.rst  line 39  {'FLOAT_CMP': True}

~~~~text
   before[1] 'hp = HEALPix(nside=16)'
   before[2] "hp = HEALPix(nside=16, order='ring')"
   before[3] "hp = HEALPix(nside=16, order='nested')"
   before[4] 'hp.npix'
   before[5] 'hp.pixel_area  # doctest: +FLOAT_CMP'
   PAGE
   | related to the HEALPix pixellization. For example, you can calculate the
   | number of pixels as well as the pixel area or resolution::
   | 
   |     >>> hp.npix
   |     3072
   |     >>> hp.pixel_area  # doctest: +FLOAT_CMP
   |     <Quantity 0.0040906154343617095 sr>
   |     >>> hp.pixel_resolution  # doctest: +FLOAT_CMP
   |     <Quantity 219.87113035631398 arcmin>
   | 
   | As you can see, when appropriate the properties and the methods on the
   | :class:`~astropy_healpix.HEALPix` class return Astropy high-level classes such as
   | :class:`~astropy.units.Quantity`, :class:`~astropy.coordinates.Longitude`, and
   | so on.
   | 
   CODE      hp.pixel_resolution  # doctest: +FLOAT_CMP
   PUBLISHED <Quantity 219.87113035631398 arcmin>
   PRINTED   <Quantity 219.87113036 arcmin>
~~~~

## 8 of 60 (row 33): pyocd 0.47.0  docs/security.md  line 176

~~~~text
   before[0] 'initdp'  !! NameError: name 'initdp' is not defined
   before[1] 'makeap 1'  !! SyntaxError: invalid syntax
   before[2] 'status'  !! NameError: name 'status' is not defined
   before[3] 'unlock'  !! NameError: name 'unlock' is not defined
   before[4] 'status'  !! NameError: name 'status' is not defined
   before[5] 'reinit'  !! NameError: name 'reinit' is not defined
   before[6] 'status'  !! NameError: name 'status' is not defined
   before[7] 'initdp'  !! NameError: name 'initdp' is not defined
   before[8] 'makeap 1'  !! SyntaxError: invalid syntax
   PAGE
   | <dd>If this register is 0, then APPROTECT is enabled (chip is locked), if 1 the chip is unlocked</dd>
   | </dl>
   | 
   | We can read the register value with `readap` and write a new value with `writeap`. Let's see if the chip is locked by
   | reading *APPROTECTSTATUS* on AP #1:
   | 
   | ```
   | >>> readap 1 0x00C
   | AP register 0x100000c = 0x00000000
   | ```
   | 
   | This chip is locked! Let's unlock it. We need to write a 1 to *ERASEALL* (on AP #1) to start the mass erase:
   | 
   | ```
   | >>> writeap 1 0x004 1
   CODE      readap 1 0x00C
   PUBLISHED AP register 0x100000c = 0x00000000
   PRINTED   SyntaxError: invalid syntax
   ERROR     SyntaxError: invalid syntax
~~~~

## 9 of 60 (row 34): gspread-formatting 1.2.1  README (PyPI long description)  line 155  {'PROMPT_MARKS_OUTPUT': True}

~~~~text
   before[0] "from gspread_formatting import *\n\nfmt = cellFormat(\n    backgroundColor=color(1, 0.9, 0.9),\n    textFormat [... 84 characters left out ...] TER'\n    )\n\n [... 3 characters left out ...] mat_cell_range(worksheet, 'A1:J1', fmt)"  !! NameError: name 'worksheet' is not defined
   before[1] "fmt = cellFormat(\n    backgroundColor=color(1, 0.9, 0.9),\n    textFormat=textFormat(bold=True, foregroundC [... 174 characters left out ...] ranges(worksheet, [('A1:J1', fmt), ('K1:K200', fmt2)])"  !! NameError: name 'worksheet' is not defined
   before[8] 'get_frozen_row_count(worksheet)\nget_frozen_column_count(worksheet)\nset_frozen(worksheet, rows=1)\nset_froze [... 4 characters left out ...] rksheet, cols=1)\nset_frozen(worksheet, rows=1, cols=0)'  !! NameError: name 'worksheet' is not defined
   before[9] "set_row_height(worksheet, 1, 42)\nset_row_height(worksheet, '1:100', 42)\nset_row_heights(worksheet, [ ('1:1 [... 107 characters left out ...] _column_widths(worksheet, [ ('A', 200), ('B:', 100) ])"  !! NameError: name 'worksheet' is not defined
   before[10] 'get_right_to_left(worksheet)\nset_right_to_left(worksheet, True)'  !! NameError: name 'worksheet' is not defined
   before[11] 'get_data_validation_rule(worksheet, label)\nset_data_validation_for_cell_range(worksheet, range, rule)\nset_data_validation_for_cell_ranges(worksheet, ranges)'  !! NameError: name 'worksheet' is not defined
   before[12] "validation_rule = DataValidationRule(\n    BooleanCondition('ONE_OF_LIST', ['1', '2', '3', '4']),\n    showC [... 134 characters left out ...] lidation_rule(w [... 1 characters left out ...] rksheet, 'A2')\neff_rule.condition.type"  !! NameError: name 'worksheet' is not defined
   PAGE
   |         BooleanCondition('ONE_OF_LIST', ['1', '2', '3', '4']),
   |         showCustomUi=True
   |     )
   |     set_data_validation_for_cell_range(worksheet, 'A2:D2', validation_rule)
   |     # data validation for A2
   |     eff_rule = get_data_validation_rule(worksheet, 'A2')
   |     eff_rule.condition.type
   |     >>> 'ONE_OF_LIST'
   |     eff_rule.showCustomUi
   |     >>> True
   |     # No data validation for A1
   |     eff_rule = get_data_validation_rule(worksheet, 'A1')
   |     eff_rule
   |     >>> None
   |     # Clear data validation rule by using None
   |     set_data_validation_for_cell_range(worksheet, 'A2', None)
   |     eff_rule = get_data_validation_rule(worksheet, 'A2')
   |     eff_rule
   |     >>> None
   | 
   | 
   | Formatting a Worksheet Using a Pandas DataFrame
   CODE      validation_rule = DataValidationRule(
    BooleanCondition('ONE_OF_LIST', ['1', '2', '3', '4']),
    showCustomUi=True
)
set_data_validation_for_cell_range(worksheet, 'A2:D2', validation_rule)
# data validation for A2
eff_rule = get_data_validation_rule(worksheet, 'A2')
eff_rule.condition.type
   PUBLISHED 'ONE_OF_LIST'
   PRINTED   NameError: name 'worksheet' is not defined
   ERROR     NameError: name 'worksheet' is not defined
~~~~

## 10 of 60 (row 36): boolean.py 5.0  docs/users_guide.rst  line 101

~~~~text
   before[4] "parse('(apple or banana and (orange or pineapple and (lemon or cherry)))')"  !! NameError: name 'parse' is not defined
   before[20] 'print(x&~x)'
   before[21] 'print(x|~x)'
   before[22] 'print(x|x)'
   before[23] 'print(x&x)'
   before[24] 'print(x&(x|y))'
   PAGE
   |     1
   |     >>> print(x|x)
   |     x
   |     >>> print(x&x)
   |     x
   |     >>> print(x&(x|y))
   |     x
   |     >>> print((x&y) | (x&~y))
   |     x
   | 
   | When simplify() is called, the following boolean logic laws are used recursively on every sub-term of the expression:
   | 
   | * :ref:`associativity`
   | * :ref:`annihilator`
   | * :ref:`idempotence`
   CODE      print((x&y) | (x&~y))
   PUBLISHED x
   PRINTED   (x&y)|(x&~y)
~~~~

## 11 of 60 (row 38): probablepeople 0.5.6  docs/index.rst  line 92

~~~~text
   before[5] 'probablepeople.tag(\'Mr George "Gob" Bluth II\')'
   before[6] "probablepeople.tag('Lucille & George Bluth')"
   before[7] "probablepeople.tag('Sitwell Housing Inc')"
   before[8] 'try:\n    tagged_name, name_type = probablepeople.tag(string)\nexcept probablepeople.RepeatedLabelError as e [... 14 characters left out ...] ecial_instructions(e.parsed_string, e.original_string)'
   before[9] "probablepeople.tag('Lucille & George Bluth')"
   PAGE
   |        >>> probablepeople.tag('Lucille & George Bluth')
   |        (OrderedDict([
   |        ('GivenName', 'Lucille'),
   |        ('And', '&'),
   |        ('SecondGivenName', 'George'),
   |        ('Surname', 'Bluth')]),
   |        'Household')
   |        >>> probablepeople.tag('Lucille & George Bluth', type='person')
   |        (OrderedDict([
   |        ('GivenName', 'Lucille'),
   |        ('And', '&'),
   |        ('SecondGivenName', 'George'),
   |        ('Surname', 'Bluth')]),
   |        'Household')
   |        >>> probablepeople.tag('Lucille & George Bluth', type='company')
   CODE      probablepeople.tag('Lucille & George Bluth', type='person')
   PUBLISHED (OrderedDict([
('GivenName', 'Lucille'),
('And', '&'),
('SecondGivenName', 'George'),
('Surname', 'Bluth')]),
'Household')
   PRINTED   ({'GivenName': 'Lucille', 'And': '&', 'SecondGivenName': 'George', 'Surname': 'Bluth'}, 'Household')
~~~~

## 12 of 60 (row 40): crate 2.5.0  docs/query.rst  line 350

~~~~text
   before[30] 'cursor.execute("SELECT flag FROM locations ORDER BY name")'  !! NameError: name 'cursor' is not defined
   before[31] 'cursor.fetchone()'  !! NameError: name 'cursor' is not defined
   before[34] 'cursor = connection.cursor(time_zone=tz_mst)'  !! NameError: name 'connection' is not defined
   before[35] 'cursor.execute("SELECT datetime_tz FROM locations ORDER BY name")'  !! NameError: name 'cursor' is not defined
   before[36] 'cursor.fetchone()'  !! NameError: name 'cursor' is not defined
   before[37] 'cursor.time_zone = datetime.timezone.utc'  !! NameError: name 'cursor' is not defined
   before[38] 'cursor.execute("SELECT datetime_tz FROM locations ORDER BY name")'  !! NameError: name 'cursor' is not defined
   before[39] 'cursor.fetchone()'  !! NameError: name 'cursor' is not defined
   before[40] 'import pytz'
   before[41] 'cursor.time_zone = pytz.timezone("Australia/Sydney")'  !! NameError: name 'cursor' is not defined
   before[42] 'cursor.execute("SELECT datetime_tz FROM locations ORDER BY name")'  !! NameError: name 'cursor' is not defined
   PAGE
   |     >>> cursor.execute("SELECT datetime_tz FROM locations ORDER BY name")
   |     >>> cursor.fetchone()
   |     [datetime.datetime(2022, 7, 18, 18, 10, 36, 758000, tzinfo=datetime.timezone.utc)]
   | 
   |     >>> import pytz
   |     >>> cursor.time_zone = pytz.timezone("Australia/Sydney")
   |     >>> cursor.execute("SELECT datetime_tz FROM locations ORDER BY name")
   |     >>> cursor.fetchone()
   |     ['foo', datetime.datetime(2022, 7, 19, 4, 10, 36, 758000, tzinfo=<DstTzInfo 'Australia/Sydney' AEST+10:00:00 STD>)]
   | 
   |     >>> try:
   |     ...     import zoneinfo
   |     ... except ImportError:
   |     ...     from backports import zoneinfo
   | 
   CODE      cursor.fetchone()
   PUBLISHED ['foo', datetime.datetime(2022, 7, 19, 4, 10, 36, 758000, tzinfo=<DstTzInfo 'Australia/Sydney' AEST+10:00:00 STD>)]
   PRINTED   NameError: name 'cursor' is not defined
   ERROR     NameError: name 'cursor' is not defined
~~~~

## 13 of 60 (row 41): rasterio 1.5.2  docs/cli.rst  line 416

~~~~text
   before[0] 'dst = scale_ratio * src + scale_offset'  !! NameError: name 'scale_ratio' is not defined
   PAGE
   | The ``insp`` command opens a dataset and an interpreter.
   | 
   | .. code-block:: console
   | 
   |     $ rio insp --ipython tests/data/RGB.byte.tif
   |     Rasterio 0.32.0 Interactive Inspector (Python 2.7.10)
   |     Type "src.meta", "src.read(1)", or "help(src)" for more information.
   |     In [1]: print(src.name)
   |     /path/rasterio/tests/data/RGB.byte.tif
   | 
   |     In [2]: print(src.bounds)
   |     BoundingBox(left=101985.0, bottom=2611485.0, right=339315.0, top=2826915.0)
   | 
   | 
   | mask
   CODE      print(src.name)
   PUBLISHED /path/rasterio/tests/data/RGB.byte.tif
   PRINTED   NameError: name 'src' is not defined
   ERROR     NameError: name 'src' is not defined
~~~~

## 14 of 60 (row 43): numeric-al 2026.12.16  docs/site/guide/tensors.md  line 24

~~~~text
   before[0] 'import numerical'
   PAGE
   | else into float64 (complex128 for a complex list or number, bool for bools alone), or into the `dtype` asked. A
   | complex input is never cast to a real dtype. Into int64, a real is truncated toward zero, as NumPy's, and NaN, an
   | infinity or a value outside int64's range is refused (`ValueError`, `OverflowError`), as Python's `int()` refuses
   | them, where NumPy's answer depends on the processor.
   | 
   | ```pycon
   | >>> import numerical
   | >>> numerical.asarray([[1, 2], [3, 4]]).dtype
   | 'int64'
   | >>> numerical.asarray([1j, 2]).dtype
   | 'complex128'
   | >>> numerical.asarray([True, False]).dtype
   | 'bool'
   | >>> numerical.asarray([2**62 + 1, -3], dtype="int64")
   | numerical.Tensor([4611686018427387905, -3], dtype=int64)
   CODE      numerical.asarray([[1, 2], [3, 4]]).dtype
   PUBLISHED 'int64'
   PRINTED   (the same text)
~~~~

## 15 of 60 (row 45): clickhouse-driver 0.2.11  docs/types.rst  line 266

~~~~text
   before[10] "client.execute('DROP TABLE IF EXISTS test')"  !! AttributeError: module 'clickhouse_driver.client' has no attribute 'execute'
   before[11] "client.execute(\n    'CREATE TABLE test (x Array(Int32)) '\n    'ENGINE = Memory'\n)"  !! AttributeError: module 'clickhouse_driver.client' has no attribute 'execute'
   before[12] "client.execute(\n    'INSERT INTO test (x) VALUES',\n    [{'x': [10, 20, 30]}, {'x': [11, 21, 31]}]\n)"  !! AttributeError: module 'clickhouse_driver.client' has no attribute 'execute'
   before[13] "client.execute('SELECT * FROM test')"  !! AttributeError: module 'clickhouse_driver.client' has no attribute 'execute'
   before[15] "client.execute('DROP TABLE IF EXISTS test')"  !! AttributeError: module 'clickhouse_driver.client' has no attribute 'execute'
   before[16] "client.execute(\n    'CREATE TABLE test (x IPv4) '\n    'ENGINE = Memory'\n)"  !! AttributeError: module 'clickhouse_driver.client' has no attribute 'execute'
   before[17] "client.execute(\n    'INSERT INTO test (x) VALUES', [\n    {'x': '192.168.253.42'},\n    {'x': 167772161},\n    {'x': IPv4Address('192.168.253.42')}\n])"  !! AttributeError: module 'clickhouse_driver.client' has no attribute 'execute'
   before[18] "client.execute('SELECT * FROM test')"  !! AttributeError: module 'clickhouse_driver.client' has no attribute 'execute'
   before[19] "client.execute('DROP TABLE IF EXISTS test')"  !! AttributeError: module 'clickhouse_driver.client' has no attribute 'execute'
   before[20] "client.execute(\n    'CREATE TABLE test (x IPv6) '\n    'ENGINE = Memory'\n)"  !! AttributeError: module 'clickhouse_driver.client' has no attribute 'execute'
   before[21] 'client.execute(\n    \'INSERT INTO test (x) VALUES\', [\n    {\'x\': \'79f4:e698:45de:a59b:2765:28e3:8d3a:35ae\'}, [... 74 characters left out ...] x\': b"y\\ [... 51 characters left out ...] }\n])'  !! AttributeError: module 'clickhouse_driver.client' has no attribute 'execute'
   PAGE
   |         >>> client.execute(
   |         ...     'INSERT INTO test (x) VALUES', [
   |         ...     {'x': '79f4:e698:45de:a59b:2765:28e3:8d3a:35ae'},
   |         ...     {'x': IPv6Address('12ff:0000:0000:0000:0000:0000:0000:0001')},
   |         ...     {'x': b"y\xf4\xe6\x98E\xde\xa5\x9b'e(\xe3\x8d:5\xae"}
   |         ... ])
   |         3
   |         >>> client.execute('SELECT * FROM test')
   |         [(IPv6Address('79f4:e698:45de:a59b:2765:28e3:8d3a:35ae'),), (IPv6Address('12ff::1'),), (IPv6Address('79f4:e698:45de:a59b:2765:28e3:8d3a:35ae'),)]
   |         >>>
   | 
   | 
   | LowCardinality(T)
   | -----------------
   | 
   CODE      client.execute('SELECT * FROM test')
   PUBLISHED [(IPv6Address('79f4:e698:45de:a59b:2765:28e3:8d3a:35ae'),), (IPv6Address('12ff::1'),), (IPv6Address('79f4:e698:45de:a59b:2765:28e3:8d3a:35ae'),)]
   PRINTED   NameError: name 'client' is not defined
   ERROR     NameError: name 'client' is not defined
~~~~

## 16 of 60 (row 55): simpy 4.1.2  docs/simpy_intro/process_interaction.rst  line 128

~~~~text
   before[5] 'def driver(env, car):\n    yield env.timeout(3)\n    car.action.interrupt()'
   before[6] 'class Car(object):\n    def __init__(self, env):\n        self.env = env\n        self.action = env.process(s [... 691 characters left out ...] f, duration):\n        yield self.env.timeout(duration)'
   before[7] 'env = simpy.Environment()'
   before[8] 'car = Car(env)'
   before[9] 'env.process(driver(env, car))'
   PAGE
   | When you compare the output of this simulation with the previous example,
   | you'll notice that the car now starts driving at time ``3`` instead of ``5``::
   | 
   |     >>> env = simpy.Environment()
   |     >>> car = Car(env)
   |     >>> env.process(driver(env, car))
   |     <Process(driver) object at 0x...>
   |     >>> env.run(until=15)
   |     Start parking and charging at 0
   |     Was interrupted. Hope, the battery is full enough ...
   |     Start driving at 3
   |     Start parking and charging at 5
   |     Start driving at 10
   |     Start parking and charging at 12
   | 
   CODE      env.run(until=15)
   PUBLISHED Start parking and charging at 0
Was interrupted. Hope, the battery is full enough ...
Start driving at 3
Start parking and charging at 5
Start driving at 10
Start parking and charging at 12
   PRINTED   (the same text)
~~~~

## 17 of 60 (row 56): portion 2.6.4  README (PyPI long description)  line 336

~~~~text
   before[61] '(P.closed(0, 1) | P.closed(2, 3)).adjacent(P.open(3, 4))'
   before[62] 'P.closed(0, 1).adjacent(P.open(1, 2) | P.open(3, 4))'
   before[63] 'P.closed(1, 2).overlaps(P.closed(2, 3))'
   before[64] 'P.closed(1, 2).overlaps(P.open(2, 3))'
   before[65] 'P.closed(0, 2) == P.closed(0, 1) | P.closed(1, 2)'
   PAGE
   | ### Comparison operators
   | 
   | Equality between intervals can be checked with the classical `==` operator:
   | 
   | ```python
   | >>> P.closed(0, 2) == P.closed(0, 1) | P.closed(1, 2)
   | True
   | >>> P.closed(0, 2) == P.open(0, 2)
   | False
   | 
   | ```
   | 
   | Moreover, intervals are comparable using `>`, `>=`, `<` or `<=`.
   | These comparison operators have a different behaviour than the usual ones.
   | For instance, `a < b` holds if all values in `a` are lower than the minimal value of `b` (i.e., `a` is entirely on the left of the lower bound of `b`).
   CODE      P.closed(0, 2) == P.open(0, 2)
   PUBLISHED False
   PRINTED   (the same text)
~~~~

## 18 of 60 (row 58): nibabel 5.5.0  doc/source/nifti_images.rst  line 175

~~~~text
   before[15] 'n2_header = n2_img.header'
   before[16] 'print(n2_header)                     # doctest: +SKIP'
   before[17] "n1_header['cal_max']"
   before[18] "n1_header['cal_max'] = 1200"
   before[19] "n1_header['cal_max']"
   PAGE
   | *****************
   | The NIfTI affines
   | *****************
   | 
   | Like other nibabel image types, NIfTI images have an affine relating the voxel
   | coordinates to world coordinates in RAS+ space:
   | 
   | >>> n1_img.affine
   | array([[ -2.  ,   0.  ,   0.  , 117.86],
   |        [ -0.  ,   1.97,  -0.36, -35.72],
   |        [  0.  ,   0.32,   2.17,  -7.25],
   |        [  0.  ,   0.  ,   0.  ,   1.  ]])
   | 
   | Unlike other formats, the NIfTI header format can specify this affine in one
   | of three ways |--| the *sform* affine, the *qform* affine and the *fall-back
   CODE      n1_img.affine
   PUBLISHED array([[ -2.  ,   0.  ,   0.  , 117.86],
       [ -0.  ,   1.97,  -0.36, -35.72],
       [  0.  ,   0.32,   2.17,  -7.25],
       [  0.  ,   0.  ,   0.  ,   1.  ]])
   PRINTED   (the same text)
~~~~

## 19 of 60 (row 61): pyregion 2.3.0  docs/getting_started.rst  line 89

~~~~text
   before[0] 'import pyregion\nregion_name = "ds9.reg"\nr = pyregion.open(region_name)'  !! FileNotFoundError: [Errno 2] No such file or directory: 'ds9.reg'
   before[3] 'print r[0]'
   before[4] 'print r[1]'
   before[5] 'print r[0].name'
   before[6] 'print r[0].coord_format'
   before[7] 'print r[0].coord_list'
   PAGE
   |   value for sky coordinates is degree.  ::
   | 
   |    >>> print r[0].coord_list
   |    [171.10095833333332, -59.250611111111112, 0.0051418888888888886]
   | 
   | * ``comment`` : comment string associated with the shape (can be None) ::
   | 
   |    >>> print r[0].comment
   |    color=cyan background
   | 
   | * ``attr`` : attributes of the shape. This includes global attributes
   |   defined by the global command and local attributes defined in the
   |   comment. The first item is a list of key-only attributes without
   |   associated values (e.g., background..) and the second item is a
   |   dictionary of attributes of key-value pairs. ::
   CODE      print r[0].comment
   PUBLISHED color=cyan background
   PRINTED   (the same text)
~~~~

## 20 of 60 (row 62): python-graphblas 2026.11.0  docs/user_guide/collections.rst  line 142

~~~~text
   before[11] 'v.nvals'  !! NameError: name 'v' is not defined
   before[12] 'v.ndim'  !! NameError: name 'v' is not defined
   before[13] 's = gb.Scalar.from_value(5)'  !! NameError: name 'gb' is not defined
   before[14] 's.dtype'  !! NameError: name 's' is not defined
   before[15] 's.value'  !! NameError: name 's' is not defined
   before[16] 's.is_empty'  !! NameError: name 's' is not defined
   before[17] 's.nvals'  !! NameError: name 's' is not defined
   before[18] 's.shape'  !! NameError: name 's' is not defined
   before[19] 's.ndim'  !! NameError: name 's' is not defined
   before[20] 'w = v.dup()'  !! NameError: name 'v' is not defined
   before[21] 'M.clear()'  !! NameError: name 'M' is not defined
   PAGE
   | Collections can be cleared using ``.clear()``. This can be used to free memory when the contents
   | of an object are no longer needed, but the object will be reused later (perhaps within a loop).
   | The shape and dtype remain unchanged, but the collection will be fully sparse (i.e. nvals == 0).
   | 
   | .. code-block:: python
   | 
   |     >>> M.clear()
   |     >>> M.nvals
   |     0
   | 
   | to_coo
   | ~~~~~~
   | 
   | To go from a collection back to the index and values, ``.to_coo()`` can be called. NumPy arrays
   | will be returned in a tuple.
   CODE      M.nvals
   PUBLISHED 0
   PRINTED   NameError: name 'M' is not defined
   ERROR     NameError: name 'M' is not defined
~~~~

## 21 of 60 (row 64): netaddr 1.3.0  docs/source/tutorial_03.rst  line 182

~~~~text
   before[36] 'IPNetwork("10.0.0.42/32") in smallone'
   before[37] 'IPNetwork("10.0.0.42/31") in smallone'
   before[38] "IPSet(['192.0.2.0'])"
   before[39] "IPSet(['192.0.2.0']) | IPSet(['192.0.2.1'])"
   before[40] "IPSet(['192.0.2.0']) | IPSet(['192.0.2.1']) | IPSet(['192.0.2.3'])"
   PAGE
   | 
   | >>> IPSet(['192.0.2.0']) | IPSet(['192.0.2.1'])
   | IPSet(['192.0.2.0/31'])
   | 
   | >>> IPSet(['192.0.2.0']) | IPSet(['192.0.2.1']) | IPSet(['192.0.2.3'])
   | IPSet(['192.0.2.0/31', '192.0.2.3/32'])
   | 
   | >>> IPSet(['192.0.2.0']) | IPSet(['192.0.2.1']) | IPSet(['192.0.2.3/30'])
   | IPSet(['192.0.2.0/30'])
   | 
   | >>> IPSet(['192.0.2.0']) | IPSet(['192.0.2.1']) | IPSet(['192.0.2.3/31'])
   | IPSet(['192.0.2.0/30'])
   | 
   | >>> IPSet(['192.0.2.0/24']) | IPSet(['192.0.3.0/24']) | IPSet(['192.0.4.0/24'])
   | IPSet(['192.0.2.0/23', '192.0.4.0/24'])
   CODE      IPSet(['192.0.2.0']) | IPSet(['192.0.2.1']) | IPSet(['192.0.2.3/30'])
   PUBLISHED IPSet(['192.0.2.0/30'])
   PRINTED   (the same text)
~~~~

## 22 of 60 (row 68): mpmath 1.4.1  docs/basics.rst  line 62

~~~~text
   before[8] 'mpf(2.5)'
   before[9] 'mpf("1.25e6")'
   before[10] 'mpf(mpf(2))'
   before[11] 'mpf("inf")'
   before[12] 'mpc(2,3)'
   PAGE
   |     >>> mpf("inf")
   |     mpf('inf')
   | 
   | The ``mpc`` type represents a complex number in rectangular form as a pair of ``mpf`` instances. It can be constr [... 17 characters left out ...] on ``complex``, a real number, or a pair of real numbers:
   | 
   |     >>> mpc(2,3)
   |     mpc(real='2.0', imag='3.0')
   |     >>> mpc(complex(2,3)).imag
   |     mpf('3.0')
   | 
   | You can mix ``mpf`` and ``mpc`` instances with each other and with Python numbers:
   | 
   |     >>> mpf(3) + 2*mpf('2.5') + 1.0
   |     mpf('9.0')
   |     >>> mp.dps = 15      # Set precision (see below)
   CODE      mpc(complex(2,3)).imag
   PUBLISHED mpf('3.0')
   PRINTED   (the same text)
~~~~

## 23 of 60 (row 69): astropy 8.0.3  docs/coordinates/performance.inc.rst  line 162  {'IGNORE_OUTPUT': True}

~~~~text
   before[49] 'frame = AltAz(obstime=obstime, location=location)'
   before[50] "crab = SkyCoord(ra='05h34m31.94s', dec='22d00m52.2s')"
   before[51] '# transform with default transformation and print duration'
   before[52] 't0 = perf_counter()'
   before[53] 'crab_altaz = crab.transform_to(frame)  # doctest:+IGNORE_WARNINGS +REMOTE_DATA'
   PAGE
   |    >>> location = EarthLocation(lon=-17.89 * u.deg, lat=28.76 * u.deg, height=2200 * u.m)
   |    >>> frame = AltAz(obstime=obstime, location=location)
   |    >>> crab = SkyCoord(ra='05h34m31.94s', dec='22d00m52.2s')
   | 
   |    >>> # transform with default transformation and print duration
   |    >>> t0 = perf_counter()
   |    >>> crab_altaz = crab.transform_to(frame)  # doctest:+IGNORE_WARNINGS +REMOTE_DATA
   |    >>> print(f'Transformation took {perf_counter() - t0:.2f} s')  # doctest:+IGNORE_OUTPUT
   |    Transformation took 1.77 s
   | 
   |    >>> # transform with interpolating astrometric values
   |    >>> t0 = perf_counter()
   |    >>> with erfa_astrom.set(ErfaAstromInterpolator(300 * u.s)): # doctest:+REMOTE_DATA
   |    ...     crab_altaz_interpolated = crab.transform_to(frame)  # doctest:+IGNORE_WARNINGS +REMOTE_DATA
   |    >>> print(f'Transformation took {perf_counter() - t0:.2f} s')  # doctest:+IGNORE_OUTPUT
   CODE      print(f'Transformation took {perf_counter() - t0:.2f} s')  # doctest:+IGNORE_OUTPUT
   PUBLISHED Transformation took 1.77 s
   PRINTED   Transformation took 2.65 s
~~~~

## 24 of 60 (row 71): dill 0.4.1  README (PyPI long description)  line 181

~~~~text
   before[5] 'dumps(absolute) == dumps(absolute, recurse=True)'  !! NameError: name 'absolute' is not defined
   before[6] "dill.settings['recurse'] = True"
   before[7] 'dumps(absolute) == dumps(absolute, recurse=True)'  !! NameError: name 'absolute' is not defined
   before[8] 'import dill.source'
   before[9] 'print(dill.source.getsource(squared))'
   before[10] 'import dill.detect'
   PAGE
   |     >>> print(dill.source.getsource(squared))
   |     squared = lambda x:x**2
   | 
   | To aid in debugging pickling issues, use *dill.detect* which provides
   | tools like pickle tracing::
   | 
   |     >>> import dill.detect
   |     >>> with dill.detect.trace():
   |     >>>     dumps(squared)
   |     ┬ F1: <function <lambda> at 0x7fe074f8c280>
   |     ├┬ F2: <function _create_function at 0x7fe074c49c10>
   |     │└ # F2 [34 B]
   |     ├┬ Co: <code object <lambda> at 0x7fe07501eb30, file "<stdin>", line 1>
   |     │├┬ F2: <function _create_code at 0x7fe074c49ca0>
   |     ││└ # F2 [19 B]
   |     │└ # Co [87 B]
   CODE      with dill.detect.trace():
    dumps(squared)
   PUBLISHED ┬ F1: <function <lambda> at 0x7fe074f8c280>
├┬ F2: <function _create_function at 0x7fe074c49c10>
│└ # F2 [34 B]
├┬ Co: <code object <lambda> at 0x7fe07501eb30, file "<stdin>", line 1>
│├┬ F2: <function _create_code at 0x7fe074c49ca0>
││└ # F2 [19 B]
│└ # Co [87 B]
├┬ D1: <dict object at 0x7fe0750d4680>
│└ # D1 [22 B]
├┬ D2: <dict object at 0x7fe074c5a1c0>
│└ # D2 [2 B]
├┬ D2: <dict object at 0x7fe074f903c0>
│├┬ D2: <dict object at 0x7fe074f8ebc0>
││└ # D2 [2 B]
│└ # D2 [23 B]
└ # F1 [180 B]
   PRINTED   b'\x80\x04\x95\xcf\x00\x00\x00\x00\x00\x00\x00\x8c\ndill._dill\x94\x8c\x10_create_function\x94\x93\x94(h\x00\x8c\x0c_create_code\x94\x93\x94(C\x00\x94K\x01K\x00 [... 233 characters left out ...] x08__main__\x94sh\x0bNNt\x94R\x94}\x94}\x94\x8c\x0f__annotations__\x94}\x94s\x86\x94b.'
~~~~

## 25 of 60 (row 72): tslearn 0.11.0  docs/backend.rst  line 50

~~~~text
   before[2] 'print(be.backend_string)'
   before[3] 'be = instantiate_backend("pytorch")'  !! ValueError: Could not use the PyTorch backend since torch is not installed
   before[4] 'print(be.backend_string)'
   before[5] 'import numpy as np'
   before[6] 'be = instantiate_backend(np.array([0]))'
   PAGE
   | 
   | If the input is a `NumPy` array, the ``NumPyBackend`` is instantiated.
   | 
   | .. code-block:: python
   | 
   |     >>> import numpy as np
   |     >>> be = instantiate_backend(np.array([0]))
   |     >>> print(be.backend_string)
   |     "numpy"
   | 
   | If the input is a `Torch` tensor, the ``PyTorchBackend`` is instantiated.
   | 
   | .. code-block:: python
   | 
   |     >>> import torch
   CODE      print(be.backend_string)
   PUBLISHED "numpy"
   PRINTED   numpy
~~~~

## 26 of 60 (row 86): skyfield 1.55  documentation/time.rst  line 419

~~~~text
   before[6] 'from skyfield.api import load\n\n# Asking the current date and time\n\nts = load.timescale()\nt = ts.now()\nprint(t.utc_jpl())'
   before[7] "from datetime import datetime\nfrom pytz import timezone\n\neastern = timezone('US/Eastern')\n\n# Converting US [... 64 characters left out ...] 32, 9)\ne = eastern.localize(d)\nt = ts.from_datetime(e)"
   before[8] "# UTC datetime\n\ndt = t.utc_datetime()\nprint('UTC: ' + str(dt))\n\n# Converting back to an Eastern Time datet [... 3 characters left out ...] .\n\ndt = t.astimezone(eastern)\nprint('EST: ' + str(dt))"
   before[9] '# Display 5 seconds around a leap second\n\nfive_seconds = [58, 59, 60, 61, 62]\nt = ts.utc(2012, 6, 30, 23,  [... 9 characters left out ...] seconds)\n\nfor string in t.utc_jpl():\n    print(string)'
   before[10] 'datetime(2012, 6, 30, 19, 59, 60)'  !! ValueError: second must be in 0..59
   PAGE
   | * `Time.utc_datetime_and_leap_second()`
   | * `Time.astimezone_and_leap_second()`
   | 
   | The leap-second return value is usually ``0`` but jumps to ``1``
   | when Skyfield is forced to represent a leap second
   | as a ``datetime`` with the incorrect time 23:59:59.
   | 
   | .. testcode::
   | 
   |     # Asking for the leap_second flag to learn the whole story
   | 
   |     dt, leap_second = t.astimezone_and_leap_second(eastern)
   | 
   |     for dt_i, leap_second_i in zip(dt, leap_second):
   |         print('{0}  leap_second = {1}'.format(dt_i, leap_second_i))
   | 
   | .. testoutput::
   | 
   |     2012-06-30 19:59:58-04:00  leap_second = 0
   |     2012-06-30 19:59:59-04:00  leap_second = 0
   CODE      # Asking for the leap_second flag to learn the whole story

dt, leap_second = t.astimezone_and_leap_second(eastern)

for dt_i, leap_second_i in zip(dt, leap_second):
    print('{0}  leap_second = {1}'.format(dt_i, leap_second_i))
   PUBLISHED 2012-06-30 19:59:58-04:00  leap_second = 0
2012-06-30 19:59:59-04:00  leap_second = 0
2012-06-30 19:59:59-04:00  leap_second = 1
2012-06-30 20:00:00-04:00  leap_second = 0
2012-06-30 20:00:01-04:00  leap_second = 0
   PRINTED   (the same text)
~~~~

## 27 of 60 (row 95): pydoe 1.8.0  docs/reference/doe_optimal.md  line 530

~~~~text
   before[31] 'build_design_matrix(candidates, degree)'  !! NameError: name 'degree' is not defined
   before[38] 'build_uniform_moment_matrix(X0)'  !! NameError: name 'X0' is not defined
   before[39] 'X0 = build_design_matrix(candidates, 2)'
   before[40] 'build_uniform_moment_matrix(X0).round(4)'
   before[41] 'from pydoe import (\n    d_optimality, a_optimality, i_optimality, c_optimality,\n    e_optimality, g_optimality, v_optimality, s_optimality,\n    t_optimality,\n)'
   before[42] 'round(d_optimality(M), 6)'
   before[43] 'round(a_optimality(M), 6)'
   PAGE
   | ...     e_optimality, g_optimality, v_optimality, s_optimality,
   | ...     t_optimality,
   | ... )
   | >>> round(d_optimality(M), 6)
   | 0.148148
   | >>> round(a_optimality(M), 6)
   | -9.0
   | >>> round(i_optimality(M, build_uniform_moment_matrix(X0)), 6)
   | -2.4357
   | >>> round(c_optimality(M, np.array([0.0, 1.0, 0.0])), 6)
   | -1.5
   | >>> round(e_optimality(M), 6)
   | 0.146149
   | >>> round(g_optimality(M, X0), 6)
   | -3.0
   CODE      round(i_optimality(M, build_uniform_moment_matrix(X0)), 6)
   PUBLISHED -2.4357
   PRINTED   NameError: name 'M' is not defined
   ERROR     NameError: name 'M' is not defined
~~~~

## 28 of 60 (row 97): zenml 0.100.0  docs/book/component-guide/service-connectors/best-security-practices.md  line 317

~~~~text
   before[0] 'from zenml.client import Client\n\nclient = Client()\n\n# Get a Service Connector client for a particular S3 b [... 613 characters left out ...] ccessible.\ns3_client.head_bucket(Bucket="zenml-demos")'
   before[1] 'from zenml.client import Client'
   PAGE
   | s3_client.head_bucket(Bucket="zenml-demos")
   | ```
   | 
   | {% code title="Example Output" %}
   | ```
   | >>> from zenml.client import Client
   | >>> 
   | >>> client = Client()
   | Unable to find ZenML repository in your current working directory (/home/stefan/aspyre/src/zenml) or any parent d [... 140 characters left out ...] . If you want to create a new repository, run zenml init.
   | Running without an active repository root.
   | >>> 
   | >>> # Get a Service Connector client for a particular S3 bucket
   | >>> connector_client = client.get_service_connector_client(
   | ...     name_id_or_prefix="aws-federation-multi",
   | ...     resource_type="s3-bucket",
   CODE      client = Client()
   PUBLISHED Unable to find ZenML repository in your current working directory (/home/stefan/aspyre/src/zenml) or any parent directories. If you want to use an existing repo [... 63 characters left out ...] riable 'ZENML_REPOSITORY_PATH'. If you want to create a new repository, run zenml init.
Running without an active repository root.
   PRINTED
~~~~

## 29 of 60 (row 106): tensorflow-text 2.22.0  docs/api_docs/python/text/SplitMergeTokenizer.md  line 189

~~~~text
   before[4] 'strings = ["HelloMonday", "DearFriday"]'
   before[5] 'labels = [[0, 1, 1, 1, 1, 0, 1, 1, 1, 1, 1],\n          [0, 1, 1, 1, 0, 1, 1, 1, 1, 1, 0]]'
   before[6] 'tokenizer = SplitMergeTokenizer()'
   before[7] 'tokens, starts, ends = tokenizer.tokenize_with_offsets(strings, labels)'
   before[8] 'tokens'
   PAGE
   | >>> strings = ["HelloMonday", "DearFriday"]
   | >>> labels = [[0, 1, 1, 1, 1, 0, 1, 1, 1, 1, 1],
   | ...           [0, 1, 1, 1, 0, 1, 1, 1, 1, 1, 0]]
   | >>> tokenizer = SplitMergeTokenizer()
   | >>> tokens, starts, ends = tokenizer.tokenize_with_offsets(strings, labels)
   | >>> tokens
   | <tf.RaggedTensor [[b'Hello', b'Monday'], [b'Dear', b'Friday']]>
   | >>> starts
   | <tf.RaggedTensor [[0, 5], [0, 4]]>
   | >>> ends
   | <tf.RaggedTensor [[5, 11], [4, 10]]>
   | ```
   | 
   | <!-- Tabular view -->
   |  <table class="responsive fixed orange">
   CODE      starts
   PUBLISHED <tf.RaggedTensor [[0, 5], [0, 4]]>
   PRINTED   NameError: name 'starts' is not defined
   ERROR     NameError: name 'starts' is not defined
~~~~

## 30 of 60 (row 107): gensim 4.4.0  docs/src/dist_lda.rst  line 43

~~~~text
   before[0] '# extract 100 LDA topics, using default parameters'
   before[1] 'lda = LdaModel(corpus=mm, id2word=id2word, num_topics=100, distributed=True)'  !! NameError: name 'mm' is not defined
   PAGE
   | with `ATLAS <https://math-atlas.sourceforge.net/>`_), the wallclock time taken drops to 3h20m.
   | 
   | To run standard batch LDA (no online updates of mini-batches) instead, you would similarly
   | call
   | 
   | .. sourcecode:: pycon
   | 
   |     >>> lda = LdaModel(corpus=mm, id2word=id2token, num_topics=100, update_every=0, passes=20, distributed=True)
   |     using distributed version with 4 workers
   |     running batch LDA training, 100 topics, 20 passes over the supplied corpus of 3199665 documets, updating model once every 3199665 documents
   |     initializing workers
   |     iteration 0, dispatching documents up to #10000/3199665
   |     iteration 0, dispatching documents up to #20000/3199665
   |     ...
   | 
   CODE      lda = LdaModel(corpus=mm, id2word=id2token, num_topics=100, update_every=0, passes=20, distributed=True)
   PUBLISHED using distributed version with 4 workers
running batch LDA training, 100 topics, 20 passes over the supplied corpus of 3199665 documets, updating model once every 3199665 documents
initializing workers
iteration 0, dispatching documents up to #10000/3199665
iteration 0, dispatching documents up to #20000/3199665
...
   PRINTED   NameError: name 'LdaModel' is not defined
   ERROR     NameError: name 'LdaModel' is not defined
~~~~

## 31 of 60 (row 109): logical-unification 0.4.7  README (PyPI long description)  line 59

~~~~text
   before[6] 'reify((1, x), {x: 2})'
   before[7] 'unify({"a": 1, "b": 2}, {"a": x, "b": 2})'
   before[8] 'unify({"a": 1, "b": 2}, {"a": x, "b": 2, "c": 3})'
   before[9] 'from collections import namedtuples'  !! ImportError: cannot import name 'namedtuples' from 'collections' (/usr/local/lib/python3.13/collections/__init__.py)
   before[10] 'ntuple = namedtuple("ntuple", ("a", "b"))'  !! NameError: name 'namedtuple' is not defined
   PAGE
   | ``` python
   | >>> unify({"a": 1, "b": 2}, {"a": x, "b": 2})
   | {~x: 1}
   | >>> unify({"a": 1, "b": 2}, {"a": x, "b": 2, "c": 3})
   | False
   | >>> from collections import namedtuples
   | >>> ntuple = namedtuple("ntuple", ("a", "b"))
   | >>> unify(ntuple(1, 2), ntuple(x, 2))
   | {~x: 1}
   | ```
   | 
   | Custom classes can be made "unifiable" with the `unifiable` decorator:
   | 
   | ```python
   | @unifiable
   CODE      unify(ntuple(1, 2), ntuple(x, 2))
   PUBLISHED {~x: 1}
   PRINTED   NameError: name 'ntuple' is not defined
   ERROR     NameError: name 'ntuple' is not defined
~~~~

## 32 of 60 (row 113): sqlmodel 0.0.53  docs/advanced/decimal.md  line 10

~~~~text
   PAGE
   | In some cases you might need to be able to store decimal numbers with guarantees about the precision.
   | 
   | This is particularly important if you are storing things like **currencies**, **prices**, **accounts**, and other [... 11 characters left out ...] ould want to know that you wouldn't have rounding errors.
   | 
   | As an example, if you open Python and sum `1.1` + `2.2` you would expect to see `3.3`, but you will actually get `3.3000000000000003`:
   | 
   | ```Python
   | >>> 1.1 + 2.2
   | 3.3000000000000003
   | ```
   | 
   | This is because of the way numbers are stored in "ones and zeros" (binary). But Python has a module and some type [... 93 characters left out ...] Decimal](https://docs.python.org/3/library/decimal.html).
   | 
   | Because databases store data in the same ways as computers (in binary), they would have the same types of issues. [... 7 characters left out ...] cause of that, they also have a special **decimal** type.
   | 
   CODE      1.1 + 2.2
   PUBLISHED 3.3000000000000003
   PRINTED   (the same text)
~~~~

## 33 of 60 (row 116): autograd 1.9.1  README (PyPI long description)  line 33

~~~~text
   before[0] 'import autograd.numpy as np  # Thinly-wrapped numpy'
   before[1] 'from autograd import grad    # The only autograd function you may ever need'
   before[2] 'def tanh(x):                 # Define a function\n    return (1.0 - np.exp((-2 * x))) / (1.0 + np.exp(-(2 * x)))\n'
   before[3] 'grad_tanh = grad(tanh)       # Obtain its gradient function'
   before[4] 'grad_tanh(1.0)               # Evaluate the gradient at x = 1.0'
   PAGE
   | >>>
   | >>> def tanh(x):                 # Define a function
   | ...     return (1.0 - np.exp((-2 * x))) / (1.0 + np.exp(-(2 * x)))
   | ...
   | >>> grad_tanh = grad(tanh)       # Obtain its gradient function
   | >>> grad_tanh(1.0)               # Evaluate the gradient at x = 1.0
   | np.float64(0.419974341614026)
   | >>> (tanh(1.0001) - tanh(0.9999)) / 0.0002  # Compare to finite differences
   | np.float64(0.41997434264973155)
   | ```
   | 
   | We can continue to differentiate as many times as we like, and use numpy's
   | vectorization of scalar-valued functions across many different input values:
   | 
   | ```python
   CODE      (tanh(1.0001) - tanh(0.9999)) / 0.0002  # Compare to finite differences
   PUBLISHED np.float64(0.41997434264973155)
   PRINTED   np.float64(0.41997434265084177)
~~~~

## 34 of 60 (row 120): scheduler 0.8.11  doc/pages/examples/quick_start.rst  line 73  {'ELLIPSIS': True}

~~~~text
   before[7] 'schedule.hourly(dt.time(minute=30, second=15), foo)  # doctest:+ELLIPSIS'
   before[8] 'schedule.daily(dt.time(hour=16, minute=30), foo)  # doctest:+ELLIPSIS'
   before[9] 'schedule.weekly(trigger.Monday(), foo)  # doctest:+ELLIPSIS'
   before[10] 'schedule.weekly(trigger.Monday(dt.time(hour=16, minute=30)), foo)  # doctest:+ELLIPSIS'
   before[11] 'schedule.once(dt.timedelta(minutes=10), foo)  # doctest:+ELLIPSIS'
   PAGE
   |     >>> schedule.once(dt.timedelta(minutes=10), foo)  # doctest:+ELLIPSIS
   |     scheduler.Job(...CYCLIC...datetime.timedelta(seconds=600)...foo...1, 1...)
   | 
   | Schedule a job that runs exactly once next monday at ``00:00``:
   | 
   | .. code-block:: pycon
   | 
   |     >>> schedule.once(trigger.Monday(), foo)  # doctest:+ELLIPSIS
   |     scheduler.Job(...WEEKLY...[Monday(time=datetime.time(0, 0))]...foo...1, 1...)
   | 
   | Schedule a job that runs exactly once at the given date at ``2022-02-15 00:45:00``:
   | 
   | .. code-block:: pycon
   | 
   |     >>> schedule.once(
   CODE      schedule.once(trigger.Monday(), foo)  # doctest:+ELLIPSIS
   PUBLISHED scheduler.Job(...WEEKLY...[Monday(time=datetime.time(0, 0))]...foo...1, 1...)
   PRINTED   scheduler.Job(<JobType.WEEKLY: 5>, [Monday(time=datetime.time(0, 0))], <function foo at 0x7fd71f9dfe20>, (), {}, 1, 1, True, datetime.datetime(2026, 12, 28, 9, 46, 40, 647886), None, False, None, None)
~~~~

## 35 of 60 (row 124): quantulum3 0.12.0  README (PyPI long description)  line 181

~~~~text
   before[25] 'quant[0].to_dict(include_unit_dict=True, include_entity_dict=True)  # same args apply to .to_json()'
   before[26] 'quant_dict = quant[0].to_dict(include_unit_dict=True, include_entity_dict=True)'
   before[27] 'quant = Quantity.from_dict(quant_dict)'  !! NameError: name 'Quantity' is not defined
   before[28] 'ent_json = "{\'name\': \'volume\', \'dimensions\': [{\'base\': \'length\', \'power\': 3}], \'uri\': \'Volume\'}"'
   before[29] 'ent = Entity.from_json(ent_json)'  !! NameError: name 'Entity' is not defined
   PAGE
   | ```
   | 
   | ### Disambiguation
   | 
   | If the parser detects an ambiguity, a classifier tries to guess the right one:
   | 
   | ```pycon
   | >>> parser.parse('I spent 20 pounds on this!')
   | [Quantity(20, "pound sterling")]
   | 
   | >>> parser.parse('It weighs no more than 20 pounds')
   | [Quantity(20, "pound-mass")]
   | ```
   | 
   | or:
   CODE      parser.parse('I spent 20 pounds on this!')
   PUBLISHED [Quantity(20, "pound sterling")]
   PRINTED   [Quantity(20, "Unit(name="pound-mass", entity=Entity("mass"), uri=Pound_(mass))")]
~~~~

## 36 of 60 (row 126): energyquantified 0.20  docs/userguide/ohlc.rst  line 376

~~~~text
   before[32] 'latest_list.to_pandas_dataframe()'  !! NameError: name 'latest_list' is not defined
   before[33] 'latest_list.to_polars_dataframe()'  !! NameError: name 'latest_list' is not defined
   before[35] "timeseries = eq.ohlc.load_front_as_timeseries(\n   'NP Futures Power Base EUR/MWh Nasdaq OHLC',\n   begin=da [... 97 characters left out ...] nth\n   field=OHLCField.CLOSE  # Load the closing price"  !! SyntaxError: '(' was never closed
   before[36] ')'  !! SyntaxError: unmatched ')'
   before[37] 'timeseries.curve'  !! NameError: name 'timeseries' is not defined
   before[38] 'timeseries.contract'  !! NameError: name 'timeseries' is not defined
   before[39] 'timeseries.data'  !! NameError: name 'timeseries' is not defined
   before[40] 'from energyquantified.metadata import OHLCField'
   before[41] "timeseries = eq.ohlc.load_delivery_as_timeseries(\n   'NP Futures Power Base EUR/MWh Nasdaq OHLC',\n   begin [... 129 characters left out ...] eld=OHLCField.CLOSE  # We want to load the CLOSE price"  !! SyntaxError: '(' was never closed
   before[42] ')'  !! SyntaxError: unmatched ')'
   before[43] 'timeseries.curve'  !! NameError: name 'timeseries' is not defined
   PAGE
   | 
   | Notice that there is an additional ``contract`` field on the time series
   | object, describing the query used to load this data:
   | 
   |    >>> timeseries.curve
   |    <Curve: "NP Futures Power Base EUR/MWh Nasdaq OHLC", curve_type=OHLC, subscription=FREEMIUM>
   | 
   |    >>> timeseries.contract
   |    <SpecificContract: period=MONTH, delivery=2020-06-01, field=CLOSE>
   | 
   |    >>> timeseries.data
   |    [<Value: date=2020-01-03 00:00:00+01:00, value=24.7>,
   |     <Value: date=2020-01-04 00:00:00+01:00, value=None>,
   |     <Value: date=2020-01-05 00:00:00+01:00, value=None>,
   |     <Value: date=2020-01-06 00:00:00+01:00, value=None>,
   CODE      timeseries.contract
   PUBLISHED <SpecificContract: period=MONTH, delivery=2020-06-01, field=CLOSE>
   PRINTED   NameError: name 'timeseries' is not defined
   ERROR     NameError: name 'timeseries' is not defined
~~~~

## 37 of 60 (row 129): nameparser 3.2.2  docs/shapes.rst  line 663

~~~~text
   before[70] 'parse("J. Smith").given'
   before[71] 'parse("E.T. Jones").given_names'
   before[72] 'parse("Jane Insp. Morse").middle'
   before[73] 'parse("Xyz. Smith, John").family'
   before[74] 'parse("John Smith Prof.").title'
   PAGE
   | chunks is the exception, read as a credential by its shape (see
   | :ref:`dotted-credentials`).
   | 
   | .. doctest::
   | 
   |     >>> parse("John Smith Prof.").title
   |     'Prof.'
   |     >>> parse("John Smith Xyz.").family
   |     'Xyz.'
   |     >>> parse("Jane Smith N.C.C.").suffix
   |     'N.C.C.'
   | 
   | That asymmetry is deliberate. The title vocabulary holds hundreds of
   | words that are ordinary surnames — ``pope``, ``judge``, ``bishop`` —
   | so inferring a trailing title from the shape alone would cost real
   CODE      parse("John Smith Xyz.").family
   PUBLISHED 'Xyz.'
   PRINTED   (the same text)
~~~~

## 38 of 60 (row 133): pyocd 0.47.0  docs/security.md  line 206

~~~~text
   before[3] 'unlock'  !! NameError: name 'unlock' is not defined
   before[4] 'status'  !! NameError: name 'status' is not defined
   before[5] 'reinit'  !! NameError: name 'reinit' is not defined
   before[6] 'status'  !! NameError: name 'status' is not defined
   before[7] 'initdp'  !! NameError: name 'initdp' is not defined
   before[8] 'makeap 1'  !! SyntaxError: invalid syntax
   before[9] 'readap 1 0x00C'  !! SyntaxError: invalid syntax
   before[10] 'writeap 1 0x004 1'  !! SyntaxError: invalid syntax
   before[11] 'readap 1 0x008'  !! SyntaxError: invalid syntax
   before[12] 'readap 1 0x008'  !! SyntaxError: invalid syntax
   before[13] 'readap 1 0x00C'  !! SyntaxError: invalid syntax
   PAGE
   | >>> readap 1 0x00C
   | AP register 0x100000c = 0x00000001
   | ```
   | 
   | It's unlocked! Let's check the `status`:
   | 
   | ```
   | >>> status
   | Security:       Unlocked
   | >>> reinit
   | >>> status
   | Security:       Unlocked
   | Core 0 status:  Halted
   | >>>
   | ```
   CODE      status
   PUBLISHED Security:       Unlocked
   PRINTED   NameError: name 'status' is not defined
   ERROR     NameError: name 'status' is not defined
~~~~

## 39 of 60 (row 140): astroquery 0.4.12  docs/vo_conesearch/client.rst  line 90

~~~~text
   before[6] 'print(my_cat.dumps())'
   before[7] "my_cat.delete_attribute('description')"
   before[8] 'print(my_cat.dumps())'
   before[9] 'from astroquery.vo_conesearch.vos_catalog import VOSDatabase'
   before[10] 'my_db = VOSDatabase.create_empty()'
   PAGE
   | Examples
   | ^^^^^^^^
   | 
   | You can choose to start with an empty database:
   | 
   | >>> from astroquery.vo_conesearch.vos_catalog import VOSDatabase
   | >>> my_db = VOSDatabase.create_empty()
   | >>> print(my_db.dumps())
   | {
   |     "__version__": 1,
   |     "catalogs": {}
   | }
   | 
   | Add the custom catalog from
   | :ref:`VO catalog examples <vo-sec-client-cat-manip-examples>` to database:
   CODE      print(my_db.dumps())
   PUBLISHED {
    "__version__": 1,
    "catalogs": {}
}
   PRINTED   (the same text)
~~~~

## 40 of 60 (row 143): unyt 3.2.0  docs/usage.rst  line 1202

~~~~text
   before[35] '3*kg + 5*m  # doctest: +ELLIPSIS +NORMALIZE_WHITESPACE +IGNORE_EXCEPTION_DETAIL'  !! UnitOperationError: The <ufunc 'add'> operator for unyt_arrays with units 'kg' (dimensions '(mass)') and 'm' (dimensions '(length)') is not well defined.
   before[38] 'velocities + 12  # doctest: +ELLIPSIS +NORMALIZE_WHITESPACE +IGNORE_EXCEPTION_DETAIL'  !! UnitOperationError: The <ufunc 'add'> operator for unyt_arrays with  [... 38 characters left out ...]  [... 9 characters left out ...]  'dimensionless' (dimensions '1') is not well defined.
   before[99] "(1.0*mile).to('lb')  # doctest: +ELLIPSIS +NORMALIZE_WHITESPACE +IGNORE_EXCEPTION_DETAIL"  !! UnitConversionError: Cannot convert between 'mile' (dim '(length)') and 'lb' (dim '(mass)').
   before[118] '(1.0*C*T*V).in_cgs()  # doctest: +ELLIPSIS +NORMALIZE_WHITESPACE +IGNORE_EXCEPTION_DETAIL'  !! UnitsNotReducible: The unit 'C*T*V' (dimensions '(length)**2*( [... 44 characters left out ...]  [... 5 characters left out ...] duced to an expression within the cgs system of units.
   before[258] 'from unyt import cm, unyt_array\n'
   before[259] 'data = [1, 2, 3]*cm\n'
   before[260] "with h5py.File('my_data.h5', 'a') as f:\n    d = f.create_dataset('my_data', data=data)\n    f['my_data'].attrs['units'] = str(data.units)\n"
   before[261] "with h5py.File('my_data.h5', 'r') as f:\n    new_data = f['my_data'][:]\n    unit_str = f['my_data'].attrs['units']\n"
   before[262] 'new_data = unyt_array(new_data, unit_str)'
   PAGE
   |   ...     f['my_data'].attrs['units'] = str(data.units)
   |   ...
   |   >>> with h5py.File('my_data.h5', 'r') as f:
   |   ...     new_data = f['my_data'][:]
   |   ...     unit_str = f['my_data'].attrs['units']
   |   ...
   |   >>> new_data = unyt_array(new_data, unit_str)
   |   >>> new_data
   |   unyt_array([1, 2, 3], 'cm')
   |   >>> os.remove('my_data.h5')
   | 
   | HDF5 Files
   | **********
   | 
   | The :mod:`unyt` library provides a hook for writing data both to a new HDF5 file and an existing file and then su [... 253 characters left out ...] tions is to write data to a file that does not exist yet:
   CODE      new_data
   PUBLISHED unyt_array([1, 2, 3], 'cm')
   PRINTED   (the same text)
~~~~

## 41 of 60 (row 144): fastnumbers 5.2.0  README (PyPI long description)  line 171

~~~~text
   before[16] "try_float('bad input', on_fail=RAISE) #doctest: +IGNORE_EXCEPTION_DETAIL"  !! ValueError: could not convert string to float: 'bad input'
   before[25] "try_int('\\u2466')"
   before[26] 'from fastnumbers import try_real'
   before[27] "try_real('56')"
   before[28] "try_real('56.0')"
   before[29] "try_real('56.0', coerce=False)"
   PAGE
   |     >>> from fastnumbers import try_real
   |     >>> try_real('56')
   |     56
   |     >>> try_real('56.0')
   |     56
   |     >>> try_real('56.0', coerce=False)
   |     56.0
   |     >>> try_real('56.07')
   |     56.07
   |     >>> try_real(56.07)
   |     56.07
   |     >>> try_real(56.0)
   |     56
   |     >>> try_real(56.0, coerce=False)
   |     56.0
   CODE      try_real('56.07')
   PUBLISHED 56.07
   PRINTED   (the same text)
~~~~

## 42 of 60 (row 147): mygene 3.2.2  README (PyPI long description)  line 311

~~~~text
   before[9] "mg.getgenes([1017,1018,'ENSG00000148795'], fields='name,symbol,entrezgene,taxid')"  !! ConnectError: [Errno -3] Temporary failure in name resolution
   before[10] "mg.getgenes([1017,1018,'ENSG00000148795'], fields='name,symbol,entrezgene,taxid', as_dataframe=True)"  !! ConnectError: [Errno -3] Temporary failure in name resolution
   before[11] " mg.query('cdk2', size=5)"  !! IndentationError: unexpected indent
   before[12] "mg.query('reporter:1000_at')"  !! ConnectError: [Errno -3] Temporary failure in name resolution
   before[13] "mg.query('symbol:cdk2', species='human')"  !! ConnectError: [Errno -3] Temporary failure in name resolution
   before[14] "mg.querymany([1017, '695'], scopes='entrezgene', species='human')"  !! ConnectError: [Errno -3] Temporary failure in name resolution
   before[15] "mg.querymany([1017, '695'], scopes='entrezgene', species=9606)"  !! ConnectError: [Errno -3] Temporary failure in name resolution
   before[16] "mg.querymany([1017, '695'], scopes='entrezgene', species=9606, as_dataframe=True)"  !! ConnectError: [Errno -3] Temporary failure in name resolution
   before[17] "mg.querymany([1017, '695', 'NA_TEST'], scopes='entrezgene', species='human')"  !! ConnectError: [Errno -3] Temporary failure in name resolution
   before[18] "kinases = mg.query('name:kinase', species='human', fetch_all=True)"
   before[19] 'kinases'
   PAGE
   | 
   |     # query all human kinases using fetch_all parameter:
   |     In [15]: kinases = mg.query('name:kinase', species='human', fetch_all=True)
   |     In [16]: kinases
   |     Out [16]" <generator object _fetch_all at 0x7fec027d2eb0>
   | 
   |     # kinases is a Python generator, now you can loop through it to get all 1073 hits:
   |     In [16]: for gene in kinases:
   |        ....:     print gene['_id'], gene['symbol']
   |     Out [16]: <output omitted here>
   | 
   | 
   | Contact
   | ========
   | Drop us any question or feedback:
   CODE      for gene in kinases:
   PUBLISHED    ....:     print gene['_id'], gene['symbol']
Out [16]: <output omitted here>
   PRINTED   IndentationError: expected an indented block after 'for' statement on line 1
   ERROR     IndentationError: expected an indented block after 'for' statement on line 1
~~~~

## 43 of 60 (row 148): matplotlib 3.11.2  doc/install/troubleshooting_faq.inc.rst  line 62

~~~~text
   before[4] 'import matplotlib as mpl'
   before[5] 'mpl.get_configdir()'
   before[6] 'import matplotlib as mpl'
   before[7] 'mpl.get_cachedir()'
   before[8] 'import matplotlib as mpl'
   PAGE
   | '/home/darren/.cache/matplotlib'
   | 
   | On Windows, both the config directory and the cache directory are
   | the same and are in your :file:`Documents and Settings` or :file:`Users`
   | directory by default:
   | 
   | >>> import matplotlib as mpl
   | >>> mpl.get_configdir()
   | 'C:\\Documents and Settings\\jdhunter\\.matplotlib'
   | >>> mpl.get_cachedir()
   | 'C:\\Documents and Settings\\jdhunter\\.matplotlib'
   | 
   | If you would like to use a different configuration directory, you can
   | do so by specifying the location in your :envvar:`MPLCONFIGDIR`
   | environment variable -- see
   CODE      mpl.get_configdir()
   PUBLISHED 'C:\\Documents and Settings\\jdhunter\\.matplotlib'
   PRINTED   '/mnt/sbx/home/.config/matplotlib'
~~~~

## 44 of 60 (row 149): logical-unification 0.4.7  README (PyPI long description)  line 113

~~~~text
   before[9] 'from collections import namedtuples'  !! ImportError: cannot import name 'namedtuples' from 'collections' (/usr/local/lib/python3.13/collections/__init__.py)
   before[10] 'ntuple = namedtuple("ntuple", ("a", "b"))'  !! NameError: name 'namedtuple' is not defined
   before[11] 'unify(ntuple(1, 2), ntuple(x, 2))'  !! NameError: name 'ntuple' is not defined
   before[13] "data = [Account(1, 'Alice', 100),\n            Account(2, 'Bob', 0),\n            Account(2, 'Charlie', 0),\n [... 21 characters left out ...] , 'Denis', 400),\n            Account(2, 'Edith', 500)]"
   before[14] "id, name, balance = var('id'), var('name'), var('balance')"
   before[15] '[unify(Account(id, name, balance), acct) for acct in data]'
   before[16] '[unify(Account(id, name, 0), acct) for acct in data]'
   before[17] "n = var('n')"
   PAGE
   |     return 1
   | 
   | 
   | @match(n)
   | def fib(n):
   |     return fib(n - 1) + fib(n - 2)
   | 
   | >>> map(fib, [0, 1, 2, 3, 4, 5, 6, 7, 8, 0])
   | [0, 1, 1, 2, 3, 5, 8, 13, 21, 34]
   | ```
   | 
   | The pattern matching can be fairly complex:
   | 
   | ```python
   | >> name, amount = var('name'), var('amount')
   CODE      map(fib, [0, 1, 2, 3, 4, 5, 6, 7, 8, 0])
   PUBLISHED [0, 1, 1, 2, 3, 5, 8, 13, 21, 34]
   PRINTED   NameError: name 'fib' is not defined
   ERROR     NameError: name 'fib' is not defined
~~~~

## 45 of 60 (row 152): cadquery 2.8.0  doc/primer.rst  line 173

~~~~text
   before[3] 'circle_wire = wire(circle(1))\ncircular_face = face(circle_wire)'  !! NameError: name 'face' is not defined
   before[4] 'from OCP.thePackageName import theClassName'  !! ModuleNotFoundError: No module named 'OCP.thePackageName'
   before[6] 'box = Workplane().box(10, 5, 5)'
   before[7] 'print(type(box))'
   before[8] 'box = Workplane().box(10, 5, 5).val()'
   before[9] 'print(type(box))'
   before[10] 'part = Workplane().box(10,5,5).circle(3).val()'
   PAGE
   |     <class cadquery.occ_impl.shapes.Solid>
   | 
   | If you are only interested in getting the context solid of your Workplane, you can use :py:meth:`Workplane.findSolid`:
   | 
   | .. code-block::
   | 
   |     >>> part = Workplane().box(10,5,5).circle(3).val()
   |     >>> print(type(part))
   |     <class cadquery.cq.Wire>
   | 
   |     >>> part = Workplane().box(10,5,5).circle(3).findSolid()
   |     >>> print(type(part))
   |     <class cadquery.occ_impl.shapes.Compound>
   |     # The return type of findSolid is either a Solid or a Compound object
   | 
   CODE      print(type(part))
   PUBLISHED <class cadquery.cq.Wire>
   PRINTED   NameError: name 'part' is not defined
   ERROR     NameError: name 'part' is not defined
~~~~

## 46 of 60 (row 158): logical-unification 0.4.7  README (PyPI long description)  line 85

~~~~text
   before[9] 'from collections import namedtuples'  !! ImportError: cannot import name 'namedtuples' from 'collections' (/usr/local/lib/python3.13/collections/__init__.py)
   before[10] 'ntuple = namedtuple("ntuple", ("a", "b"))'  !! NameError: name 'namedtuple' is not defined
   before[11] 'unify(ntuple(1, 2), ntuple(x, 2))'  !! NameError: name 'ntuple' is not defined
   before[12] '@unifiable\nclass Account(object):\n    def __init__(self, id, name, balance):\n        self.id = id\n        self.name = name\n        self.balance = balance'
   before[13] "data = [Account(1, 'Alice', 100),\n            Account(2, 'Bob', 0),\n            Account(2, 'Charlie', 0),\n [... 21 characters left out ...] , 'Denis', 400),\n            Account(2, 'Edith', 500)]"
   before[14] "id, name, balance = var('id'), var('name'), var('balance')"
   before[15] '[unify(Account(id, name, balance), acct) for acct in data]'
   PAGE
   | >>> id, name, balance = var('id'), var('name'), var('balance')
   | >>> [unify(Account(id, name, balance), acct) for acct in data]
   | [{~name: 'Alice', ~balance: 100, ~id: 1},
   | {~name: 'Bob', ~balance: 0, ~id: 2},
   | {~name: 'Charlie', ~balance: 0, ~id: 2},
   | {~name: 'Denis', ~balance: 400, ~id: 2},
   | {~name: 'Edith', ~balance: 500, ~id: 2}]
   | >>> [unify(Account(id, name, 0), acct) for acct in data]
   | [False,
   | {~name: 'Bob', ~id: 2},
   | {~name: 'Charlie', ~id: 2},
   | False,
   | False]
   | ```
   | 
   CODE      [unify(Account(id, name, 0), acct) for acct in data]
   PUBLISHED [False,
{~name: 'Bob', ~id: 2},
{~name: 'Charlie', ~id: 2},
False,
False]
   PRINTED   [False, {~id: 2, ~name: 'Bob'}, {~id: 2, ~name: 'Charlie'}, False, False]
~~~~

## 47 of 60 (row 159): rasterio 1.5.2  docs/topics/reading.rst  line 43

~~~~text
   before[1] "src = rasterio.open('tests/data/RGB.byte.tif')"  !! RasterioIOError: tests/data/RGB.byte.tif: No such file or directory
   before[2] 'src'  !! NameError: name 'src' is not defined
   before[3] 'src.name'  !! NameError: name 'src' is not defined
   before[4] 'src.mode'  !! NameError: name 'src' is not defined
   before[5] 'src.closed'  !! NameError: name 'src' is not defined
   before[6] "open('/lol/wut.tif')"  !! FileNotFoundError: [Errno 2] No such file or directory: '/lol/wut.tif'
   PAGE
   | 
   | .. code-block:: python
   | 
   |     >>> open('/lol/wut.tif')
   |     Traceback (most recent call last):
   |      ...
   |     FileNotFoundError: [Errno 2] No such file or directory: '/lol/wut.tif'
   |     >>> rasterio.open('/lol/wut.tif')
   |     Traceback (most recent call last):
   |      ...
   |     rasterio.errors.RasterioIOError: No such file or directory
   | 
   | Datasets generally have one or more bands (or layers). Following the GDAL
   | convention, these are indexed starting with the number 1. The first band of
   | a file can be read like this:
   CODE      rasterio.open('/lol/wut.tif')
   PUBLISHED Traceback (most recent call last):
 ...
rasterio.errors.RasterioIOError: No such file or directory
   PRINTED   RasterioIOError: /lol/wut.tif: No such file or directory
   ERROR     RasterioIOError: /lol/wut.tif: No such file or directory
~~~~

## 48 of 60 (row 161): unyt 3.2.0  docs/usage.rst  line 625

~~~~text
   before[35] '3*kg + 5*m  # doctest: +ELLIPSIS +NORMALIZE_WHITESPACE +IGNORE_EXCEPTION_DETAIL'  !! UnitOperationError: The <ufunc 'add'> operator for unyt_arrays with units 'kg' (dimensions '(mass)') and 'm' (dimensions '(length)') is not well defined.
   before[38] 'velocities + 12  # doctest: +ELLIPSIS +NORMALIZE_WHITESPACE +IGNORE_EXCEPTION_DETAIL'  !! UnitOperationError: The <ufunc 'add'> operator for unyt_arrays with  [... 38 characters left out ...]  [... 9 characters left out ...]  'dimensionless' (dimensions '1') is not well defined.
   before[99] "(1.0*mile).to('lb')  # doctest: +ELLIPSIS +NORMALIZE_WHITESPACE +IGNORE_EXCEPTION_DETAIL"  !! UnitConversionError: Cannot convert between 'mile' (dim '(length)') and 'lb' (dim '(mass)').
   before[118] '(1.0*C*T*V).in_cgs()  # doctest: +ELLIPSIS +NORMALIZE_WHITESPACE +IGNORE_EXCEPTION_DETAIL'  !! UnitsNotReducible: The unit 'C*T*V' (dimensions '(length)**2*( [... 44 characters left out ...]  [... 5 characters left out ...] duced to an expression within the cgs system of units.
   before[125] 'from unyt import UnitSystem'
   before[126] "atomic_unit_system = UnitSystem('atomic', 'nm', 'mp', 'fs', 'nK', 'rad')"
   before[127] "atomic_unit_system['energy'] = 'eV'"
   before[128] 'atomic_unit_system'
   before[129] 'print(atomic_unit_system)'
   PAGE
   |      current_mks: A
   |      luminous_intensity: cd
   |      logarithmic: Np
   |     Other Units:
   |      energy: eV
   |    >>> print(atomic_unit_system)
   |    atomic
   |    >>> atomic_unit_system['number_density']
   |    nm**(-3)
   |    >>> atomic_unit_system['angular_momentum']
   |    mp*nm**2/fs
   | 
   | It is also legal to define a unit system using :class:`unyt.Unit
   | <unyt.unit_object.Unit>` instances:
   | 
   CODE      atomic_unit_system['number_density']
   PUBLISHED nm**(-3)
   PRINTED   (the same text)
~~~~

## 49 of 60 (row 164): marisa-trie 1.4.2  docs/tutorial.rst  line 177

~~~~text
   before[30] 'pairs = [("apple", "fruit"), ("app", "prefix"), ("banana", "fruit")]'
   before[31] 'trie = marisa_trie.StringTrie(pairs)'
   before[32] 'trie.save("my_string_trie.bin")'
   before[33] 'trie.get("apple")'
   before[34] 'trie.get("missing", "N/A")'
   PAGE
   |       >>> trie.get("apple")
   |       "fruit"
   |       >>> trie.get("missing", "N/A")
   |       "N/A"
   | 
   | * Common prefix search (prefixes of a query key)::
   | 
   |       >>> trie.prefixes("application")
   |       ["app"]
   |       >>> trie.prefix_items("application")
   |       [("app", "prefix")]
   | 
   | * Predictive search (keys/items under a prefix)::
   | 
   |       >>> trie.keys("app")
   CODE      trie.prefixes("application")
   PUBLISHED ["app"]
   PRINTED   ['app']
~~~~

## 50 of 60 (row 166): galois 0.5.1  README (PyPI long description)  line 163

~~~~text
   before[4] 'issubclass(GF, np.ndarray)'  !! NameError: name 'np' is not defined
   before[5] 'x = GF([236, 87, 38, 112]); x'
   before[6] 'isinstance(x, galois.FieldArray)'
   before[7] 'isinstance(x, np.ndarray)'  !! NameError: name 'np' is not defined
   before[8] 'y = np.array([109, 17, 108, 224]); y'  !! NameError: name 'np' is not defined
   before[9] 'y = y.view(GF); y'  !! NameError: name 'y' is not defined
   PAGE
   | working with integer NumPy arrays.
   | 
   | Set the element representation by passing the `repr` keyword argument to `galois.GF()` or by calling the `repr()`
   | classmethod. Choose whichever element representation is most convenient.
   | 
   | ```python
   | # The default is the integer representation
   | In [12]: x
   | Out[12]: GF([236,  87,  38, 112], order=3^5)
   | 
   | In [13]: GF.repr("poly"); x
   | Out[13]:
   | GF([2α^4 + 2α^3 + 2α^2 + 2,               α^4 + 2α,
   |              α^3 + α^2 + 2,      α^4 + α^3 + α + 1], order=3^5)
   | 
   CODE      x
   PUBLISHED GF([236,  87,  38, 112], order=3^5)
   PRINTED   (the same text)
~~~~

## 51 of 60 (row 170): gmpy2 2.3.2  docs/advmpz.rst  line 17

~~~~text
   before[0] 'from gmpy2 import xmpz'
   before[1] 'a = xmpz(123)'
   before[2] 'b = a'
   before[3] 'a += 1'
   PAGE
   | 
   | .. doctest::
   | 
   |     >>> from gmpy2 import xmpz
   |     >>> a = xmpz(123)
   |     >>> b = a
   |     >>> a += 1
   |     >>> a
   |     xmpz(124)
   |     >>> b
   |     xmpz(124)
   | 
   | The ability to change an `xmpz` object in-place allows for efficient and
   | rapid bit manipulation.
   | 
   CODE      a
   PUBLISHED xmpz(124)
   PRINTED   (the same text)
~~~~

## 52 of 60 (row 171): imbalanced-learn 0.14.2  doc/over_sampling.rst  line 173

~~~~text
   before[17] "df_adult, y_adult = fetch_openml(\n    'adult', version=2, as_frame=True, return_X_y=True)"  !! URLError: <urlopen error [Errno -3] Temporary failure in name resolution>
   before[19] 'df_resampled, y_resampled = ros.fit_resample(df_adult, y_adult)'  !! NameError: name 'df_adult' is not defined
   before[25] 'X_resampled, y_resampled = ADASYN().fit_resample(X, y)'
   before[26] 'print(sorted(Counter(y_resampled).items()))'
   before[27] 'clf_adasyn = LogisticRegression().fit(X_resampled, y_resampled)'
   before[28] 'from imblearn.over_sampling import BorderlineSMOTE'
   before[29] 'X_resampled, y_resampled = BorderlineSMOTE().fit_resample(X, y)'
   PAGE
   | The :class:`BorderlineSMOTE` :cite:`han2005borderline`,
   | :class:`SVMSMOTE` :cite:`nguyen2009borderline`, and
   | :class:`KMeansSMOTE` :cite:`last2017oversampling` offer some variant of the
   | SMOTE algorithm::
   | 
   |   >>> from imblearn.over_sampling import BorderlineSMOTE
   |   >>> X_resampled, y_resampled = BorderlineSMOTE().fit_resample(X, y)
   |   >>> print(sorted(Counter(y_resampled).items()))
   |   [(0, 4674), (1, 4674), (2, 4674)]
   | 
   | When dealing with mixed data type such as continuous and categorical features,
   | none of the presented methods (apart of the class :class:`RandomOverSampler`)
   | can deal with the categorical features. The :class:`SMOTENC`
   | :cite:`chawla2002smote` is an extension of the :class:`SMOTE` algorithm for
   | which categorical data are treated differently::
   CODE      print(sorted(Counter(y_resampled).items()))
   PUBLISHED [(0, 4674), (1, 4674), (2, 4674)]
   PRINTED   [(np.int64(0), 4674), (np.int64(1), 4674), (np.int64(2), 4674)]
~~~~

## 53 of 60 (row 173): pydoe 1.8.0  docs/reference/response_surface.md  line 402

~~~~text
   before[1] 'bbdesign(n, center)'  !! NameError: name 'n' is not defined
   before[16] 'design, blocks = block_ccdesign(n, center=(4, 4))  # (1)!'  !! NameError: name 'n' is not defined
   before[19] 'small_composite_design(n, center=(4, 4))  # (1)!'  !! NameError: name 'n' is not defined
   before[23] 'a'
   before[24] 'H, a = star(2, alpha="rotatable")'
   before[25] 'H'
   before[26] 'float(star(5, alpha="rotatable", n_cube=16)[1])'
   before[27] 'repeat_center(n, repeat)'  !! NameError: name 'n' is not defined
   PAGE
   | - `n`: number of factors.
   | - `repeat`: number of center points.
   | 
   | Returns a `repeat`-by-`n` array of zeros, the center-point portion of a
   | design in coded units.
   | 
   | ```pycon
   | >>> repeat_center(3, 2)
   | array([[0., 0., 0.],
   |        [0., 0., 0.]])
   | ```
   | 
   | ### Stacking designs (`union`) {#union}
   | 
   | ```python
   CODE      repeat_center(3, 2)
   PUBLISHED array([[0., 0., 0.],
       [0., 0., 0.]])
   PRINTED   NameError: name 'repeat_center' is not defined
   ERROR     NameError: name 'repeat_center' is not defined
~~~~

## 54 of 60 (row 174): cadquery 2.8.0  doc/primer.rst  line 226

~~~~text
   before[3] 'circle_wire = wire(circle(1))\ncircular_face = face(circle_wire)'  !! NameError: name 'face' is not defined
   before[4] 'from OCP.thePackageName import theClassName'  !! ModuleNotFoundError: No module named 'OCP.thePackageName'
   before[14] 'solid_box = box(10, 10, 10)\npart = Workplane(obj=solid_box)\n# And you can continue your modelling in the f [... 1 characters left out ...] uent API\npart = part.faces(">Z").circle(1).extrude(10)'  !! TypeError: 'Solid' object is not callable
   before[16] 'box = box(10,5,5)'  !! TypeError: 'Workplane' object is not callable
   before[18] 'box = box(10,5,5).wrapped'  !! TypeError: 'Workplane' object is not callable
   before[19] 'print(type(box))'
   before[20] 'occt_box = BRepPrimAPI_MakeBox(5,5,5).Solid()'
   before[21] 'print(type(occt_box))'
   before[22] 'direct_api_box = Solid(occt_box)'
   PAGE
   | .. code-block::
   | 
   |     >>> occt_box = BRepPrimAPI_MakeBox(5,5,5).Solid()
   |     >>> print(type(occt_box))
   |     <class OCP.TopoDS.TopoDS_Solid>
   | 
   |     >>> direct_api_box = Solid(occt_box)
   |     >>> print(type(direct_api_box))
   |     <class cadquery.occ_impl.shapes.Solid>
   | 
   | .. note::
   |   You can cast into the direct API the types found `here <https://dev.opencascade.org/doc/refman/html/class_topo_d_s___shape.html>`_
   | 
   | Multimethods
   | ------------
   CODE      print(type(direct_api_box))
   PUBLISHED <class cadquery.occ_impl.shapes.Solid>
   PRINTED   NameError: name 'direct_api_box' is not defined
   ERROR     NameError: name 'direct_api_box' is not defined
~~~~

## 55 of 60 (row 176): pystac-client 0.9.1  docs/usage.rst  line 548

~~~~text
   before[32] 'for page in results.pages():\n    for collection in page.collections():\n        print(collection.id)'  !! NameError: name 'results' is not defined
   before[33] 'for collection_dict in results.collections_as_dicts():\n    print(collection_dict["id"])'  !! NameError: name 'results' is not defined
   before[35] "catalog = Client.open('https://planetarycomputer.microsoft.com/api/stac/v1')"  !! APIError: HTTPSConnectionPool(host='planetarycomputer.microsoft.com', port=4 [... 32 characters left out ...] ... 168 characters left out ...] ' ([Errno -3] Temporary failure in name resolution)"))
   before[36] "results = catalog.search(\n    max_items=5,\n    bbox=[-73.21, 43.99, -73.12, 44.05],\n    datetime=['2019-01-01T00:00:00Z', '2019-01-02T00:00:00Z'],\n)"  !! NameError: name 'catalog' is not defined
   before[37] 'for item in results.items():\n    print(item.id)'  !! NameError: name 'results' is not defined
   before[38] 'for ic in results.pages():\n    for item in ic.items:\n        print(item.id)'  !! NameError: name 'results' is not defined
   before[39] 'for item_dict in results.items_as_dicts():\n    print(item_dict["id"])'  !! NameError: name 'results' is not defined
   before[40] 'from pystac_client import Client'
   before[41] 'results = Client.open(\'https://planetarycomputer.microsoft.com/api/stac/v1\').search(\n    sortby="properties.datetime"\n)'  !! APIError: HTTPSConnectionPool [... 79 characters left out ...] ... 168 characters left out ...] ' ([Errno -3] Temporary failure in name resolution)"))
   before[42] 'results = Client.open(\'https://planetarycomputer.microsoft.com/api/stac/v1\').search(\n    sortby="-properties.datetime,+id,+collection"\n)'  !! APIError: HT [... 96 characters left out ...] ... 168 characters left out ...] ' ([Errno -3] Temporary failure in name resolution)"))
   before[43] 'results = Client.open(\'https://planetarycomputer.microsoft.com/api/stac/v1\').search(\n    sortby=["-properties.datetime", "+id" , "+collection" ]\n)'  !! AP [... 106 characters left out ...] ... 168 characters left out ...] ' ([Errno -3] Temporary failure in name resolution)"))
   PAGE
   |     ... )
   |     >>> results = Client.open('https://planetarycomputer.microsoft.com/api/stac/v1').search(
   |     ...     sortby="-properties.datetime,+id,+collection"
   |     ... )
   |     >>> results = Client.open('https://planetarycomputer.microsoft.com/api/stac/v1').search(
   |     ...     sortby=["-properties.datetime", "+id" , "+collection" ]
   |     ... )
   |     >>> results = Client.open('https://planetarycomputer.microsoft.com/api/stac/v1').search(
   |     ...     sortby=[
   |                 {"direction": "desc", "field": "properties.datetime"},
   |                 {"direction": "asc", "field": "id"},
   |                 {"direction": "asc", "field": "collection"},
   |             ]
   |     ... )
   | 
   | Loading data
   CODE      results = Client.open('https://planetarycomputer.microsoft.com/api/stac/v1').search(
    sortby=[
   PUBLISHED             {"direction": "desc", "field": "properties.datetime"},
            {"direction": "asc", "field": "id"},
            {"direction": "asc", "field": "collection"},
        ]
... )
   PRINTED   SyntaxError: '[' was never closed
   ERROR     SyntaxError: '[' was never closed
~~~~

## 56 of 60 (row 178): shapely 2.2.0  docs/manual.rst  line 1550

~~~~text
   before[193] 'from shapely import wkt'
   before[194] "p1 = wkt.loads('POLYGON((0 0, 1 0, 1 1, 0 1, 0 0))')"
   before[195] "p2 = wkt.loads('POLYGON((0.5 0, 1.5 0, 1.5 1, 0.5 1, 0.5 0))')"
   before[196] 'p1 & p2'
   before[197] 'p1 | p2'
   PAGE
   |   >>> from shapely import wkt
   |   >>> p1 = wkt.loads('POLYGON((0 0, 1 0, 1 1, 0 1, 0 0))')
   |   >>> p2 = wkt.loads('POLYGON((0.5 0, 1.5 0, 1.5 1, 0.5 1, 0.5 0))')
   |   >>> p1 & p2
   |   <POLYGON ((0.5 0, 0.5 1, 1 1, 1 0, 0.5 0))>
   |   >>> p1 | p2
   |   <POLYGON ((0 0, 0 1, 0.5 1, 1 1, 1.5 1, 1.5 0, 1 0, 0.5 0, 0 0))>
   |   >>> p1 - p2
   |   <POLYGON ((0 0, 0 1, 0.5 1, 0.5 0, 0 0))>
   |   >>> (p1 ^ p2).wkt
   |   'MULTIPOLYGON (((0 0, 0 1, 0.5 1, 0.5 0, 0 0)), ((1 1, 1.5 1, 1.5 0, 1 0, 1 1)))'
   | 
   | 
   | Constructive Methods
   | --------------------
   CODE      p1 - p2
   PUBLISHED <POLYGON ((0 0, 0 1, 0.5 1, 0.5 0, 0 0))>
   PRINTED   (the same text)
~~~~

## 57 of 60 (row 180): formulas 1.3.4  README (PyPI long description)  line 243

~~~~text
   before[9] 'xl_model.calculate()'  !! NameError: name 'xl_model' is not defined
   before[10] 'xl_model.write(dirpath=dir_output)'  !! NameError: name 'xl_model' is not defined
   before[11] 'dsp = xl_model.dsp'  !! NameError: name 'xl_model' is not defined
   before[12] 'dsp.plot(view=False)  # Set view=True to plot in the default browser.'  !! NameError: name 'dsp' is not defined
   before[13] 'xl_model.calculate(\n    inputs={\n        "\'[excel.xlsx]\'!INPUT_A": 3,  # To overwrite the default value.\n  [... 149 characters left out ...]  # To define [... 3 characters left out ...] e outputs that you want to calculate.\n)'  !! NameError: name 'xl_model' is not defined
   before[14] 'func = xl_model.compile(\n    inputs=[\n        "\'[excel.xlsx]\'!INPUT_A",  # First argument of the function. [... 160 characters left out ...] l.xlsx]DATA\' [... 4 characters left out ...] \n    ] # To define function outputs.\n)'  !! NameError: name 'xl_model' is not defined
   before[15] 'func'
   before[16] '[v.value[0, 0] for v in func(3, 1)]  # To retrieve the data.'  !! TypeError: iteration over a 0-d array
   before[17] 'func.plot(view=False)  # Set view=True to plot in the default browser.'
   before[18] 'xl = formulas.ExcelModel().from_ranges(\n    "\'[%s]DATA\'!C2:D2" % fpath,  # Output range.\n    "\'[%s]DATA\'!B4" % fpath,  # Output cell.\n)'
   before[19] 'dsp = xl.dsp'
   PAGE
   | you can use the *from_ranges* method of the *ExcelModel*:
   | 
   | >>> xl = formulas.ExcelModel().from_ranges(
   | ...     "'[%s]DATA'!C2:D2" % fpath,  # Output range.
   | ...     "'[%s]DATA'!B4" % fpath,  # Output cell.
   | ... )
   | >>> dsp = xl.dsp
   | >>> sorted(dsp.data_nodes)
   | ["'[excel.xlsx]'!INPUT_A",
   |  "'[excel.xlsx]'!INPUT_B",
   |  "'[excel.xlsx]'!INPUT_C",
   |  "'[excel.xlsx]DATA'!A2",
   |  "'[excel.xlsx]DATA'!A3",
   |  "'[excel.xlsx]DATA'!A3:A4",
   |  "'[excel.xlsx]DATA'!A4",
   CODE      sorted(dsp.data_nodes)
   PUBLISHED ["'[excel.xlsx]'!INPUT_A",
 "'[excel.xlsx]'!INPUT_B",
 "'[excel.xlsx]'!INPUT_C",
 "'[excel.xlsx]DATA'!A2",
 "'[excel.xlsx]DATA'!A3",
 "'[excel.xlsx]DATA'!A3:A4",
 "'[excel.xlsx]DATA'!A4",
 "'[excel.xlsx]DATA'!B2",
 "'[excel.xlsx]DATA'!B3",
 "'[excel.xlsx]DATA'!B4",
 "'[excel.xlsx]DATA'!C2",
 "'[excel.xlsx]DATA'!D2"]
   PRINTED   ["'[excel.xlsx]DATA'!B4", "'[excel.xlsx]DATA'!C2:D2", start]
~~~~

## 58 of 60 (row 182): specutils 2.5.0  docs/spectrum.rst  line 421  {'FLOAT_CMP': True}

~~~~text
   before[15] "spec = urllib.request.urlopen('https://dr20.sdss.org/sas/dr20/spectro/sdss/redux/26/spectra/0751/spec-0751-52251-0160.fits') # doctest: +REMOTE_DATA"  !! URLError: <urlopen error [Errno -3] Temporary failure in name resolution>
   before[16] 'Spectrum.read(spec, format="SDSS-III/IV spec") # doctest: +REMOTE_DATA'  !! NameError: name 'spec' is not defined
   before[17] 'from astroquery.sdss import SDSS  # doctest: +REMOTE_DATA'  !! ModuleNotFoundError: No module named 'astroquery'
   before[18] 'specs = SDSS.get_spectra(plate=751, mjd=52251, fiberID=160, data_release=14)  # doctest: +REMOTE_DATA'  !! NameError: name 'SDSS' is not defined
   before[19] 'Spectrum.read(specs[0], format="SDSS-III/IV spec")  # doctest: +REMOTE_DATA'  !! NameError: name 'specs' is not defined
   before[57] 'upper = [SkyCoord(ra=205.5, dec=27.5, unit=u.deg), SpectralCoord(4.9, unit=u.um)]'
   before[58] 'spec.crop(lower, upper)  # doctest: +IGNORE_WARNINGS +FLOAT_CMP'
   before[59] 'spec = Spectrum(spectral_axis=np.arange(5000, 5010) * u.AA,\n                flux=np.random.default_rng(12345).random((5, 10)) * u.Jy)'
   before[60] 'spec.mean()  # doctest: +FLOAT_CMP'
   before[61] "spec.mean(axis='spatial')  # doctest: +FLOAT_CMP"
   PAGE
   | 
   | It is also possible to supply your own function for the collapse operation by
   | calling `~specutils.Spectrum.collapse()` and providing a callable function
   | to the ``method`` argument.
   | 
   | .. code-block:: python
   | 
   |     >>> spec.collapse(method=np.nanmean, axis=1)  # doctest: +FLOAT_CMP
   |     <Quantity [0.51412398, 0.52665713, 0.31419772, 0.71556421, 0.41959918] Jy>
   | 
   | Reference/API
   | -------------
   | 
   | .. automodapi:: specutils
   |     :no-main-docstr:
   CODE      spec.collapse(method=np.nanmean, axis=1)  # doctest: +FLOAT_CMP
   PUBLISHED <Quantity [0.51412398, 0.52665713, 0.31419772, 0.71556421, 0.41959918] Jy>
   PRINTED   (the same text)
~~~~

## 59 of 60 (row 187): scikit-spatial 11.0.0  docs/source/objects/triangle.rst  line 36

~~~~text
   before[1] 'triangle = Triangle([0, 0], [1, 0], [0, 1])'
   before[2] 'triangle'
   before[3] 'triangle.classify()'
   before[4] 'triangle.is_right()'
   before[5] "triangle.angle('A').round(3)"
   PAGE
   | Several methods are parametrized to specify a side or vertex of the triangle. For example, the `angle` method is  [... 34 characters left out ...] ' to denote the vertex. The angle is returned in radians.
   | 
   | >>> triangle.angle('A').round(3)
   | 1.571
   | 
   | Because this is a common pattern for the triangle, a `multiple` method is provided to make multiple calls of the  [... 91 characters left out ...] rom side 'a', vertex 'B' being across from side 'b', etc.
   | 
   | >>> [x.round(3) for x in triangle.multiple('angle', 'ABC')]
   | [1.571, 0.785, 0.785]
   | 
   | The following line returns the three lengths of the triangle.
   | 
   | >>> [x.round(3) for x in triangle.multiple('length', 'abc')]
   | [1.414, 1.0, 1.0]
   | 
   CODE      [x.round(3) for x in triangle.multiple('angle', 'ABC')]
   PUBLISHED [1.571, 0.785, 0.785]
   PRINTED   [np.float64(1.571), np.float64(0.785), np.float64(0.785)]
~~~~

## 60 of 60 (row 189): astroquery 0.4.12  docs/besancon/besancon.rst  line 38

~~~~text
   before[0] 'from astroquery.besancon import Besancon'
   before[1] "#besancon_model = Besancon.query(glon=10.5, glat=0.0, email='<e-mail>')"
   PAGE
   |     Loading page...
   |     Waiting 30s for model to finish (elapsed wait time 120s, total 456)
   |     Loading page...
   |     Awaiting Besancon file...
   |     Downloading ftp://sasftp.obs-besancon.fr/modele/modele2003/1407398212.212272.resu
   |     |============================================================================================================ [... 3 characters left out ...] =========================| 2.5M/2.5M (100.00%)         0s
   | 
   |     >>> # B.pprint()
   |      Dist  Mv   CL Typ   LTef logg Age Mass  J-K   J-H   V-K    H-K    K    [Fe/H]   l     b     Av   Mbol 
   |     ----- ---- --- ---- ----- ---- --- ---- ----- ----- ------ ----- ------ ------ ----- ----- ----- ------
   |      0.87 12.5   5  7.5 3.515 4.99   5 0.24 0.966 0.649  5.408 0.318  17.44  -0.02 10.62 -0.38 0.637 10.844
   |      0.91 13.0   5  7.5 3.506 5.03   1 0.21 0.976 0.671  5.805 0.305 17.726   0.13 10.62 -0.38 0.669 11.312
   |      0.97 18.5   5  7.9  3.39 5.32   7 0.08 0.804 0.634  8.634  0.17 20.518  -0.46 10.62 -0.38 0.716    0.0
   |      1.01 15.2   5  7.9 3.465 5.14   1 0.13 1.045 0.649  7.015 0.396 18.957   0.22 10.62 -0.38 0.748 13.353
   |      1.01 16.5   5  7.8 3.435 5.27   5 0.09 1.024 0.701  7.545 0.323 19.642  -0.09 10.62 -0.38 0.748    0.0
   CODE      # B.pprint()
   PUBLISHED  Dist  Mv   CL Typ   LTef logg Age Mass  J-K   J-H   V-K    H-K    K    [Fe/H]   l     b     Av   Mbol
----- ---- --- ---- ----- ---- --- ---- ----- ----- ------ ----- ------ ------ ----- ----- ----- ------
 0.87 12.5   5  7.5 3.515 4.99   5 0.24 0.966 0.649  5.408 0.318  17.44  -0.02 10.62 -0.38 0.637 10.844
 0.91 13.0   5  7.5 3.506 5.03   1 0.21 0.976 0.671  5.805 0.305 17.726   0.13 10.62 -0.38 0.669 11.312
 0.97 18.5   5  7.9  3.39 5.32   7 0.08 0.804 0.634  8.634  0.17 20.518  -0.46 10.62 -0.38 0.716    0.0
 1.01 15.2   5  7.9 3.465 5.14   1 0.13 1.045 0.649  7.015 0.396 18.957   0.22 10 [... 2151 characters left out ...] 141 11.686 0.642 35.087  -2.59 10.62 -0.38  11.8    0.0
46.97 17.9   6  9.0 3.389 8.19   9  0.7 1.233 1.161  9.536 0.072 38.563  -1.42 10.62 -0.38  11.8    0.0
47.45 17.3   6  9.0 3.485 8.19   9  0.7 1.933 1.471 10.826 0.462 36.579  -2.25 10.62 -0.3
[... 222 more characters, sha256 2d9ff7833026d0ca]
   PRINTED
~~~~
