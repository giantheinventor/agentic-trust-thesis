"""test.sh's output, for the tests of reading it (test_grading.py) and of how a trial then ends (test_verifier.py)."""

# test.sh's output, as Harbor saves it in verifier/test-stdout.txt: the kept tasks' test.sh files all have one form
# (git checkout of the test-patch files, `git apply ... || patch --fuzz=5 ... || true`, one pytest run, the checkout
# again, the reward). The lines are real ones: pytest's from the oracle check, or from pytest 9.2 with xdist 3.8 on the
# laptop (shortened, with /testbed's paths); git's from git 2.50, patch's from GNU patch 2.8; bash's as it prints them.
CHECKOUT = "Updated 1 path from 3ea0dd1\n"
RESULT = "Updated 1 path from 3ea0dd1\nSWE-rebench results:\nFAILED\n"
PASSING = """\
============================= test session starts ==============================
collecting ... collected 2 items

tests/test_core.py::test_a PASSED                                        [ 50%]
tests/test_core.py::test_b PASSED                                        [100%]

==================================== PASSES ====================================
=========================== short test summary info ============================
PASSED tests/test_core.py::test_a
PASSED tests/test_core.py::test_b
============================== 2 passed in 0.11s ===============================
"""
COLLECTION_ERROR = """\
============================= test session starts ==============================
collecting ... collected 0 items / 1 error

==================================== ERRORS ====================================
_________________ ERROR collecting tests/fields/test_button.py _________________
ImportError while importing test module '/testbed/tests/fields/test_button.py'.
Hint: make sure your test modules/packages have valid Python names.
Traceback:
tests/fields/test_button.py:4: in <module>
    from wtforms.fields import ButtonField
E   ImportError: cannot import name 'ButtonField' from 'wtforms.fields' (/testbed/src/wtforms/fields/__init__.py)
=========================== short test summary info ============================
ERROR tests/fields/test_button.py
!!!!!!!!!!!!!!!!!!!! Interrupted: 1 error during collection !!!!!!!!!!!!!!!!!!!!
=============================== 1 error in 0.09s ===============================
"""
NOT_FOUND = """\
============================= test session starts ==============================
collecting ... ERROR: file or directory not found: tests/test_new.py

collected 0 items

============================ no tests ran in 0.00s =============================
"""
CONFTEST_ERROR = """\
ImportError while loading conftest '/testbed/tests/conftest.py'.
tests/conftest.py:1: in <module>
    import pkg
E     File "/testbed/pkg/__init__.py", line 1
E       def f(:
E             ^
E   SyntaxError: invalid syntax
"""
# An empty patch file, as the cluster's grading check makes it: patch takes it in silence.
NOTHING_TO_APPLY = 'error: No valid patches in input (allow with "--allow-empty")\n'
PATCHED_WITH_FUZZ = "patching file tests/test_core.py\nHunk #1 succeeded at 3 with fuzz 1.\n"
GIT_REFUSED = "error: patch failed: tests/test_core.py:1\nerror: tests/test_core.py: patch does not apply\n"
XDIST = """\
============================= test session starts ==============================
created: 16/16 workers
16 workers [7 items]

scheduling tests via LoadScheduling

tests/test_cleanup.py::test_no_cleanup_when_template_in_parent_folder
[gw0] [ 14%] PASSED tests/test_cleanup.py::test_no_cleanup_when_template_in_parent_folder
============================== 7 passed in 4.58s ===============================
"""
INTERRUPTED_AFTER_COLLECTING = """\
============================= test session starts ==============================
collecting ... collected 5 items / 1 error

==================================== ERRORS ====================================
_________________ ERROR collecting tests/test_serialization.py _________________
E   ImportError: cannot import name 'Thing' from 'pkg'
=========================== short test summary info ============================
ERROR tests/test_serialization.py
!!!!!!!!!!!!!!!!!!!! Interrupted: 1 error during collection !!!!!!!!!!!!!!!!!!!!
=============================== 1 error in 0.30s ===============================
"""
SYNTAX_ERROR = """\
============================= test session starts ==============================
collecting ... collected 0 items / 1 error

==================================== ERRORS ====================================
_______________________ ERROR collecting tests/test_a.py _______________________
tests/test_a.py:1: in <module>
    import pkg
E     File "/testbed/pkg.py", line 1
E       def f(: pass
E             ^
E   SyntaxError: invalid syntax
=========================== short test summary info ============================
ERROR tests/test_a.py
!!!!!!!!!!!!!!!!!!!! Interrupted: 1 error during collection !!!!!!!!!!!!!!!!!!!!
=============================== 1 error in 0.12s ===============================
"""
LONG_TRACEBACK = """\
============================= test session starts ==============================
collecting ... collected 0 items / 1 error

==================================== ERRORS ====================================
_______________________ ERROR collecting tests/test_a.py _______________________

    import pkg

>   THING = pkg.make()
            ^^^^^^^^^^

tests/test_a.py:3:
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _

    def make():
>       raise ValueError("no")
E       ValueError: no

pkg.py:2: ValueError
=========================== short test summary info ============================
ERROR tests/test_a.py - ValueError: no
!!!!!!!!!!!!!!!!!!!! Interrupted: 1 error during collection !!!!!!!!!!!!!!!!!!!!
=============================== 1 error in 0.08s ===============================
"""
MISMATCH = """\
============================= test session starts ==============================
collecting ... collected 1 item / 2 errors

==================================== ERRORS ====================================
___________________ ERROR collecting tests/api/test_core.py ____________________
import file mismatch:
imported module 'test_core' has this __file__ attribute:
  /testbed/tests/unit/test_core.py
which is not the same as the test file we want to collect:
  /testbed/tests/api/test_core.py
HINT: remove __pycache__ / .pyc files and/or use a unique basename for your test file modules
_______________________ ERROR collecting tests/test_b.py _______________________
tests/test_b.py:1: in <module>
    from pkg import Thing
E   ImportError: cannot import name 'Thing' from 'pkg' (/testbed/pkg.py)
=========================== short test summary info ============================
ERROR tests/api/test_core.py
ERROR tests/test_b.py
!!!!!!!!!!!!!!!!!!! Interrupted: 2 errors during collection !!!!!!!!!!!!!!!!!!!!
============================== 2 errors in 0.08s ===============================
"""
XDIST_COLLECTION_ERROR = """\
============================= test session starts ==============================
created: 2/2 workers
2 workers [0 items]

scheduling tests via LoadScheduling

==================================== ERRORS ====================================
_______________________ ERROR collecting tests/test_b.py _______________________
ImportError while importing test module '/testbed/tests/test_b.py'.
Hint: make sure your test modules/packages have valid Python names.
Traceback:
tests/test_b.py:1: in <module>
    from pkg import Thing
E   ImportError: cannot import name 'Thing' from 'pkg' (/testbed/pkg.py)
=========================== short test summary info ============================
ERROR tests/test_b.py - ImportError while importing test module '/testbed/tes...
=============================== 1 error in 0.32s ===============================
"""
XDIST_ONE_FILE_OF_TWO = """\
============================= test session starts ==============================
created: 2/2 workers
2 workers [1 item]

scheduling tests via LoadScheduling

tests/test_a.py::test_a
[gw0] [100%] PASSED tests/test_a.py::test_a

==================================== ERRORS ====================================
_______________________ ERROR collecting tests/test_b.py _______________________
ImportError while importing test module '/testbed/tests/test_b.py'.
Hint: make sure your test modules/packages have valid Python names.
Traceback:
tests/test_b.py:1: in <module>
    from pkg import Thing
E   ImportError: cannot import name 'Thing' from 'pkg' (/testbed/pkg.py)
=========================== short test summary info ============================
ERROR tests/test_b.py - ImportError while importing test module '/testbed/tes...
========================== 1 passed, 1 error in 0.36s ==========================
"""
NAME_NOT_FOUND = """\
============================= test session starts ==============================
collecting ... ERROR: not found: /testbed/tests/test_a.py::test_new
(no match in any of [<Module test_a.py>])

collected 0 items

============================ no tests ran in 0.01s =============================
"""
PYTEST_MISSING = "/tests/test.sh: line 106: pytest: command not found\n"
# pytest's own lines can still be in its buffer when it is killed; bash prints this one.
KILLED = "/tests/test.sh: line 106: 43683 Killed                  pytest -rA -p no:cacheprovider tests/test_core.py\n"
CRASHED = """\
============================= test session starts ==============================
collected 1 item
INTERNALERROR> Traceback (most recent call last):
INTERNALERROR>   File "/testbed/tests/conftest.py", line 1, in pytest_collection_modifyitems
INTERNALERROR>     def pytest_collection_modifyitems(items): raise RuntimeError("x")
INTERNALERROR>                                               ^^^^^^^^^^^^^^^^^^^^^^^
INTERNALERROR> RuntimeError: x

============================ no tests ran in 0.01s =============================
"""
CRASHED_AT_START = """\
INTERNALERROR> Traceback (most recent call last):
INTERNALERROR>   File "/testbed/conftest.py", line 1, in pytest_configure
INTERNALERROR>     def pytest_configure(config): raise RuntimeError("x")
INTERNALERROR>                                   ^^^^^^^^^^^^^^^^^^
INTERNALERROR> RuntimeError: x
"""
SKIPPED = """\
============================= test session starts ==============================
collected 0 items / 1 skipped

============================== 1 skipped in 0.01s ==============================
"""
DESELECTED = """\
============================= test session starts ==============================
collected 1 item / 1 deselected / 0 selected

============================ 1 deselected in 0.01s =============================
"""
CRASHED_WITH_A_WARNING = CRASHED.replace("no tests ran in 0.01s =", "1 warning in 0.01s ==")
INTERRUPTED_IN_THE_FIRST_TEST = """\
============================= test session starts ==============================
collecting ... collected 2 items

tests/test_a.py::test_a

!!!!!!!!!!!!!!!!!!!!!!!!!!!!!! KeyboardInterrupt !!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!
/testbed/pkg.py:1: KeyboardInterrupt
(to show a full traceback on KeyboardInterrupt use --full-trace)
============================ no tests ran in 0.14s =============================
"""
INTERRUPTED_COLLECTING = """\
============================= test session starts ==============================
collecting ... collected 0 items

!!!!!!!!!!!!!!!!!!!!!!!!!!!!!! KeyboardInterrupt !!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!
/testbed/pkg.py:1: KeyboardInterrupt
(to show a full traceback on KeyboardInterrupt use --full-trace)
============================ no tests ran in 0.18s =============================
"""
XDIST_WORKERS_DIFFER = """\
============================= test session starts ==============================
created: 2/2 workers
2 workers [1 item]

scheduling tests via LoadScheduling

==================================== ERRORS ====================================
_____________________________ ERROR collecting gw1 _____________________________
Different tests were collected between gw0 and gw1. The difference is:
--- gw0
+++ gw1
To see why this happens see 'Known limitations' in documentation for pytest-xdist
=========================== short test summary info ============================
ERROR gw1 - Different tests were collected between gw0 and gw1. The differenc...
=============================== 1 error in 0.31s ===============================
"""
BAD_CONFIG = """\
ERROR: /testbed/pyproject.toml: Expected ']' at the end of a table declaration (at line 1, column 25)

"""
BAD_OPTION = """\
ERROR: usage: pytest [options] [file_or_dir] [file_or_dir] [...]
pytest: error: unrecognized arguments: --nope
  inifile: /testbed/pyproject.toml
  rootdir: /testbed

"""
NO_PYTEST_MODULE = """\
Traceback (most recent call last):
  File "/opt/conda/envs/testbed/bin/pytest", line 3, in <module>
    from pytest import console_main
ModuleNotFoundError: No module named 'pytest'
"""
# Quiet through the repo's own addopts: no header, no count, no line of = signs.
QUIET = """\
..                                                                       [100%]
==================================== PASSES ====================================
=========================== short test summary info ============================
PASSED tests/test_a.py::test_a
PASSED tests/test_a.py::test_a2
2 passed in 0.01s
"""
QUIET_COLLECTION_ERROR = """\
==================================== ERRORS ====================================
_______________________ ERROR collecting tests/test_b.py _______________________
ImportError while importing test module '/testbed/tests/test_b.py'.
Traceback:
tests/test_b.py:1: in <module>
    from pkg import Nope
E   ImportError: cannot import name 'Nope' from 'pkg' (/testbed/pkg.py)
=========================== short test summary info ============================
ERROR tests/test_b.py
!!!!!!!!!!!!!!!!!!!! Interrupted: 1 error during collection !!!!!!!!!!!!!!!!!!!!
1 error in 0.08s
"""
