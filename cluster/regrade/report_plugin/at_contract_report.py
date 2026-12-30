"""A pytest plugin the grader adds to the contract-test runs (ticket 31, regrade/runs.py): it records each test's result
and, for a failure, the exception pytest caught, which pytest's own text output doesn't name reliably.

    PYTHONPATH=<this folder> AT_CONTRACT_REPORT=<folder> pytest -p at_contract_report …

One JSON line per event, into <folder>/<process id>.jsonl, so that xdist's worker processes don't share a file:
- {"event": "loaded"} when pytest imports the plugin, before it loads any conftest.py;
- one line per test and phase (setup, call, teardown): the file, pytest's node id, the phase, the outcome, and for a
  failure the exception: its type, the names of its classes, its message, the innermost frame it was raised in, and for
  a missing module or name, the file of the module it was looked for in (None if there is no such module);
- one line per collector that failed (a test file that doesn't import, say), with the same;
- one line for a conftest.py that failed to load before the session started, with the same: pytest then stops at once.
pytest wraps a test module's ImportError in its own CollectError, and a conftest.py's in ConftestImportFailure; the error
recorded is the ImportError itself.

It runs inside the task's container with the task's Python and pytest, whatever their versions: standard library only,
nothing newer than Python 3.6 and pytest 3.
"""

import inspect
import json
import os
import sys

import pytest

OUT = os.environ.get("AT_CONTRACT_REPORT", "")
MESSAGE_CHARS = 2000


def _write(entry):
    if not OUT:
        return
    with open(os.path.join(OUT, "%d.jsonl" % os.getpid()), "a") as f:
        f.write(json.dumps(entry) + "\n")


def _path(node):
    path = getattr(node, "path", None) or getattr(node, "fspath", None)
    return os.path.abspath(str(path)) if path is not None else None


WRAPPERS = ("CollectError", "ConftestImportFailure")  # pytest's errors around a module's own


def _root(exc):
    """The exception behind pytest's wrappers: its cause, or the one it was raised while handling."""
    for _ in range(5):
        if type(exc).__name__ not in WRAPPERS:
            break
        inner = exc.__cause__ or exc.__context__
        if inner is None:
            break
        exc = inner
    return exc


def _error(excinfo):
    if excinfo is None:
        return None
    exc = _root(excinfo.value)
    filename, line = None, None
    tb = exc.__traceback__
    while tb is not None:  # the innermost frame from a file: not importlib's frozen ones
        name = tb.tb_frame.f_code.co_filename
        if not name.startswith("<"):
            filename, line = os.path.abspath(name), tb.tb_lineno
        tb = tb.tb_next
    cls = type(exc)
    try:
        message = str(exc)
    except Exception:  # an exception whose __str__ fails
        message = ""
    return {
        "type": "%s.%s" % (cls.__module__, getattr(cls, "__qualname__", cls.__name__)),
        "classes": [c.__name__ for c in cls.__mro__],
        "message": message[:MESSAGE_CHARS],
        "file": filename,
        "line": line,
        "owner": _owner(exc),
    }


def _module_file(name):
    """The file of the module `name`, or of the nearest package above it that exists; None if none does."""
    import importlib.util

    parts = str(name).split(".")
    for i in range(len(parts), 0, -1):
        try:
            spec = importlib.util.find_spec(".".join(parts[:i]))
        except Exception:  # a parent that fails to import, or a name that is no module
            spec = None
        if spec is not None:
            locations = list(spec.submodule_search_locations or [])
            found = spec.origin if spec.origin not in (None, "namespace") else (locations[0] if locations else None)
            return os.path.abspath(found) if found else None
    return None


def _owner(exc):
    """For a missing module or name, the file of the module it was looked for in: an ImportError's module (`from m
    import x`, `import m.x`), or the module of the object an AttributeError names (Python 3.10 on); None otherwise."""
    if isinstance(exc, ImportError) and getattr(exc, "name", None):
        return _module_file(exc.name)
    obj = getattr(exc, "obj", None) if isinstance(exc, AttributeError) else None
    if obj is None:
        return None
    module = obj if inspect.ismodule(obj) else sys.modules.get(getattr(obj if inspect.isclass(obj) else type(obj),
                                                                       "__module__", ""))  # fmt: skip
    path = getattr(module, "__file__", None)
    return os.path.abspath(path) if path else None


class _Info(object):
    """An exception in the shape of pytest's ExceptionInfo, as far as _error reads it."""

    def __init__(self, value):
        self.value = value


_write({"event": "loaded", "pytest": pytest.__version__})


@pytest.hookimpl(hookwrapper=True)
def pytest_load_initial_conftests(early_config, parser, args):
    """A conftest.py next to the tests given is loaded before the session starts; if it fails, pytest stops."""
    outcome = yield
    if outcome.excinfo is not None:
        failure = outcome.excinfo[1]
        path = getattr(failure, "path", None) or getattr(failure, "fspath", None)
        _write({"path": os.path.abspath(str(path)) if path else None, "nodeid": "", "when": "collect",
                "outcome": "failed", "error": _error(_Info(failure))})


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    entry = {"path": _path(item), "nodeid": report.nodeid, "when": report.when, "outcome": report.outcome}
    if report.failed:
        entry["error"] = _error(call.excinfo)
    _write(entry)


@pytest.hookimpl(hookwrapper=True)
def pytest_make_collect_report(collector):
    outcome = yield
    report = outcome.get_result()
    if report.failed:
        call = getattr(report, "call", None)  # set by pytest's own hook for collect_one_node
        entry = {"path": _path(collector), "nodeid": report.nodeid, "when": "collect", "outcome": "failed",
                 "error": _error(getattr(call, "excinfo", None))}
        _write(entry)
