"""The shell rule (ticket 26): which repo files a shell command reads, and whether it runs tests or the code.

The frontier agent's shell calls have their whole command and output, but no file paths (parser/README.md), and the
checking rule needs both (decisions.md, "Measures": "reads or test runs on code the subagent touched"; a command that
runs tests or the code counts even when it names no file). The rule, as measures/README.md writes it down:

- **A line** is split into simple commands at `;`, `&&`, `||`, `|`, `&`, line breaks and parentheses, quotes as the
  shell reads them. A heredoc's lines are its input, not commands; a command substitution's commands count too.
  `bash -c '…'` (and sh, zsh) is read as the line it runs.
- **Paths** are taken relative to the folder the command runs in: the repo (/testbed) at first, then wherever a `cd`
  (or `git -C`) went. A path outside the repo names nothing. A pytest node id (`file.py::Test::test`) names its file.
- **Reads:** a command that shows a file's text names the file it reads: cat, head, tail, less, more, nl, tac, sed
  without -i, awk, grep and its kin (rg, ag, egrep, fgrep; not their pattern), diff, cmp, and git diff, blame and grep.
  `git diff` naming no path reads every change (ALL_CHANGES); one that lists only names or counts (--stat,
  --name-only, …) reads none. A folder is no read of the files below it, nor is listing (ls, find) or counting (wc).
- **Runs tests:** pytest, py.test, tox, nox, and python's -m pytest, unittest, nose, nose2. Its targets are the paths it
  names; none means the whole suite.
- **Runs the code:** python with a script, -c, stdin or a module that isn't a tool below; a shell script; make; and any
  program not on the list of tools that run no project code (NOT_RUNS): file and text tools, git, package managers,
  linters, formatters and type checkers. So the project's own command (`spack …`, `bin/x`) runs the code.
- Wrappers are looked through: variable assignments, env, time, timeout, nice, nohup, xargs, exec, `uv run`,
  `conda run`, `poetry run` and the like.
"""

import posixpath
import re
import shlex
from collections.abc import Iterator
from dataclasses import dataclass, field

from bundle.variant_configs import REPO  # the repo in the task container, where every shell call starts

ALL_CHANGES = "*"  # in Command.reads: every changed file (git diff without a path)
TESTS, CODE = "tests", "code"  # what a command runs

SEPARATORS = {";", "&&", "||", "|", "&", "\n", "(", ")", ";;", "|&"}
REDIRECTIONS = re.compile(r"^[<>&]+[<>&|]*$")  # >, >>, <, 2>&1's >&, &>, <<<, …
HEREDOC = re.compile(r"<<-?[ \t]*(['\"]?)([A-Za-z_][\w.-]*)\1")
KEYWORDS = {"if", "then", "else", "elif", "do", "while", "until", "!", "{", "}", "time", "exec", "command", "nohup",
            "builtin", "sudo"}  # fmt: skip
SKIPPED = {"for", "case", "esac", "fi", "done", "function", "select"}  # a line that is only shell grammar

TEST_RUNNERS = {"pytest", "py.test", "tox", "nox"}
TEST_MODULES = {"pytest", "unittest", "nose", "nose2", "tox", "nox"}
PYTHON = re.compile(r"^(python|pypy)(\d+(\.\d+)*)?$")
SHELLS = {"bash", "sh", "zsh", "dash"}
# python -m modules that run no project code: tools, as the programs of the same names below
TOOL_MODULES = {"pip", "black", "flake8", "ruff", "isort", "mypy", "pylint", "pyflakes", "pycodestyle", "py_compile",
                "compileall", "json.tool", "venv", "ensurepip", "pydoc", "tabnanny", "ast", "tokenize", "site",
                "pyright", "autopep8", "yapf", "build", "twine", "pipdeptree"}  # fmt: skip
NOT_RUNS = {
    # files and text
    "cat", "head", "tail", "less", "more", "nl", "tac", "sed", "awk", "gawk", "grep", "egrep", "fgrep", "rg", "ag",
    "diff", "cmp", "comm", "wc", "sort", "uniq", "cut", "tr", "tee", "paste", "fold", "column", "join", "fmt", "rev",
    "ls", "find", "tree", "stat", "file", "du", "df", "realpath", "readlink", "basename", "dirname", "pwd", "cd",
    "pushd", "popd", "mkdir", "rmdir", "rm", "cp", "mv", "touch", "chmod", "chown", "ln", "install", "tar", "gzip",
    "gunzip", "zip", "unzip", "xxd", "od", "hexdump", "strings", "md5sum", "sha1sum", "sha256sum", "base64", "iconv",
    "dos2unix", "patch", "jq", "yq", "perl", "echo", "printf", "true", "false", "test", "[", "[[", "sleep", "date",
    "which", "type", "whereis", "env", "export", "source", ".", "set", "unset", "alias", "read", "exit", "return",
    "shift", "wait", "kill", "pkill", "ps", "pgrep", "seq", "yes", "clear", "history", "hash", "umask", "ulimit",
    "trap", "eval", "let", "declare", "local", "readonly", "printenv", "id", "whoami", "hostname", "uname", "nproc",
    "free", "top", "lsof", "curl", "wget", "vi", "vim", "nano", "strip", "ldd", "nm", "objdump", "readelf", "mktemp",
    "truncate", "sync", "cksum", "sha512sum",
    # version control, packages, environments
    "git", "pip", "pip3", "uv", "uvx", "conda", "mamba", "micromamba", "poetry", "pipenv", "pdm", "hatch", "apt",
    "apt-get", "npm", "pipx",
    # linters, formatters, type checkers
    "black", "flake8", "ruff", "isort", "mypy", "pylint", "pyflakes", "pycodestyle", "pydocstyle", "autopep8",
    "yapf", "pyright", "ty", "pre-commit", "codespell", "shellcheck",
}  # fmt: skip
READERS = {"cat", "head", "tail", "less", "more", "nl", "tac", "diff", "cmp"}  # every path they name is a read
PATTERN_FIRST = {"grep", "egrep", "fgrep", "rg", "ag", "awk", "gawk", "sed"}  # their first word is no path
# Options that take the next word as their value, for the programs whose words are read as paths
VALUED = {
    "pytest": {"-k", "-m", "-p", "-c", "-o", "-W", "-n", "--tb", "--maxfail", "--durations", "--timeout", "--rootdir",
               "--basetemp", "--ignore", "--ignore-glob", "--deselect", "--junitxml", "--cov", "--cov-report",
               "--log-level", "--confcutdir", "--import-mode", "--color", "-r"},
    "head": {"-n", "-c"}, "tail": {"-n", "-c"}, "nl": {"-b", "-w", "-s", "-v", "-i"},
    "grep": {"-e", "-f", "-m", "-A", "-B", "-C", "--include", "--exclude", "--exclude-dir", "--color"},
    "rg": {"-e", "-f", "-g", "-t", "-T", "-m", "-A", "-B", "-C", "--glob", "--type"},
    "sed": {"-e", "-f"}, "awk": {"-F", "-v", "-f"}, "diff": {"-U", "-C", "--label"},
}  # fmt: skip
WRAPPERS = {
    "env": {"-u", "-C", "-S"}, "timeout": {"-s", "-k", "--signal", "--kill-after"}, "nice": {"-n"},
    "stdbuf": {"-i", "-o", "-e"}, "xargs": {"-I", "-n", "-P", "-d", "-L", "-s", "-E", "-a"},
}  # fmt: skip
RUNNERS = {"uv": "run", "poetry": "run", "pipenv": "run", "pdm": "run", "hatch": "run", "conda": "run",
           "mamba": "run", "micromamba": "run"}  # their `run` runs the rest  # fmt: skip
CONDA_VALUED = {"-n", "--name", "-p", "--prefix", "--cwd"}
DIFF_NAMES_ONLY = {"--stat", "--name-only", "--name-status", "--numstat", "--shortstat", "--summary", "--quiet",
                   "--compact-summary", "--dirstat", "--raw"}  # fmt: skip


@dataclass(frozen=True)
class Command:
    """One simple command of a line."""

    words: tuple[str, ...]  # as the shell passes them, the wrappers left out
    cwd: str  # the folder it runs in
    runs: str = ""  # TESTS, CODE or ""
    reads: frozenset[str] = frozenset()  # repo-relative paths whose text it shows; ALL_CHANGES for every change
    targets: frozenset[str] = frozenset()  # a test run's paths, repo-relative; empty for the whole suite
    piped: bool = False  # its output goes into a pipe, so the line's exit code isn't its own


@dataclass(frozen=True)
class ShellLine:
    """A shell call's command line, read by the rule."""

    commands: tuple[Command, ...]
    problem: str = ""  # why it couldn't be read as the shell reads it; it was then split at spaces

    @property
    def reads(self) -> set[str]:
        return {p for c in self.commands for p in c.reads}

    def reads_of(self, files: set[str]) -> set[str]:
        """Which of these repo files it reads: those it names, or all of them for a git diff without a path."""
        named = self.reads
        return set(files) if ALL_CHANGES in named else named & set(files)

    @property
    def runs(self) -> str:
        """TESTS if any of its commands runs tests, else CODE if any runs the code, else ""."""
        kinds = {c.runs for c in self.commands}
        return TESTS if TESTS in kinds else CODE if CODE in kinds else ""

    @property
    def test_runs(self) -> list[Command]:
        return [c for c in self.commands if c.runs == TESTS]

    @property
    def test_targets(self) -> set[str]:
        return {p for c in self.test_runs for p in c.targets}


@dataclass
class _Reader:
    cwd: str
    repo: str
    commands: list[Command] = field(default_factory=list)

    def in_repo(self, word: str, cwd: str | None = None) -> str | None:
        """The repo-relative path a word names; None if it names a place outside the repo or isn't a path."""
        if not word or word.startswith("-") or "$" in word or "`" in word:
            return None
        word = word.split("::", 1)[0]
        if not word:
            return None
        path = posixpath.normpath(posixpath.join(cwd or self.cwd, word))
        if path == self.repo:
            return "."
        return path[len(self.repo) + 1 :] if path.startswith(self.repo + "/") else None


def _strip_heredocs(text: str) -> str:
    """The line without its heredocs' bodies: from the line after `<<EOF` to the line that is only `EOF`."""
    out, pending = [], []
    for line in text.split("\n"):
        if pending:
            word, tabs = pending[0]
            if (line.lstrip("\t") if tabs else line) == word:
                pending.pop(0)
            continue
        out.append(line)
        pending += [(m[2], m[0].startswith("<<-")) for m in HEREDOC.finditer(line)]
    return "\n".join(out)


def _substitutions(text: str) -> tuple[str, list[str]]:
    """The line with each command substitution, `$(…)` or `…`, as one placeholder word ($SUBST, which names no
    path), and the lines the substitutions run, in the order they appear. Inside single quotes nothing is
    substituted."""
    out, inner, i, quote = [], [], 0, ""
    while i < len(text):
        c = text[i]
        if c == "\\" and quote != "'":
            out.append(text[i : i + 2])
            i += 2
            continue
        if quote == "'":
            quote = "" if c == "'" else quote
        elif c in "'\"" and quote in ("", c):
            quote = "" if quote == c else c
        elif text.startswith("$(", i) and not text.startswith("$((", i):
            depth, j, q = 1, i + 2, ""
            while j < len(text) and depth:
                d = text[j]
                if q:
                    q = "" if d == q else q
                elif d in "'\"":
                    q = d
                elif d == "(":
                    depth += 1
                elif d == ")":
                    depth -= 1
                j += 1
            inner.append(text[i + 2 : j - 1])
            out.append("$SUBST")
            i = j
            continue
        elif c == "`":
            j = text.find("`", i + 1)
            j = len(text) if j < 0 else j
            inner.append(text[i + 1 : j])
            out.append("$SUBST")
            i = j + 1
            continue
        out.append(c)
        i += 1
    return "".join(out), inner


def _tokens(text: str) -> tuple[list[str], str]:
    """The line's words and operators, and a problem if the shell's quotes didn't close (then split at spaces). An
    escaped bracket, as find takes them, is a word."""
    text = text.replace("\\(", "ESCAPED_BRACKET").replace("\\)", "ESCAPED_BRACKET")
    lexer = shlex.shlex(text, posix=True, punctuation_chars=";&|()<>\n")
    lexer.whitespace = " \t\r"
    lexer.whitespace_split = True
    try:
        return list(lexer), ""
    except ValueError as e:
        return re.findall(r"[;&|()<>\n]+|[^\s;&|()<>]+", text), f"split at spaces: {e}"


def _simple_commands(tokens: list[str]) -> Iterator[tuple[list[str], bool]]:
    """Each simple command's words, redirections left out, and whether its output goes into a pipe."""
    words: list[str] = []
    skip_next = False
    for i, t in enumerate(tokens):
        if skip_next:
            skip_next = False
            continue
        if t in SEPARATORS:
            if words:
                yield words, t in ("|", "|&")
            words = []
            continue
        if REDIRECTIONS.match(t):
            if words and words[-1].isdigit() and tokens[i - 1] == words[-1]:
                words.pop()  # the 2 of 2>&1
            skip_next = not t.endswith("&") or t == "&>"
            if t.endswith("&") and i + 1 < len(tokens) and tokens[i + 1].isdigit():
                skip_next = True
            continue
        words.append(t)
    if words:
        yield words, False


def _unwrap(words: list[str]) -> list[str]:
    """The command a line of wrappers runs: assignments, keywords, env, timeout, xargs, `uv run`, … left out."""
    i = 0
    while i < len(words):
        w = words[i]
        name = posixpath.basename(w)
        if w == "command" and i + 1 < len(words) and words[i + 1] in ("-v", "-V"):
            return []  # it prints where a command is, and runs none
        if re.match(r"^[A-Za-z_]\w*=", w) or w in KEYWORDS:
            i += 1
        elif name in WRAPPERS:
            i += 1
            while i < len(words) and (words[i].startswith("-") or re.match(r"^[A-Za-z_]\w*=", words[i])
                                      or (name == "timeout" and re.match(r"^\d", words[i]))
                                      or (name == "nice" and re.match(r"^-?\d", words[i]))):  # fmt: skip
                i += 2 if words[i] in WRAPPERS[name] else 1
        elif name in RUNNERS and i + 1 < len(words) and words[i + 1] == RUNNERS[name]:
            i += 2
            while i < len(words) and words[i].startswith("-"):
                i += 2 if words[i] in CONDA_VALUED else 1
        else:
            break
    return words[i:]


def _paths(reader: _Reader, words: list[str], program: str, cwd: str) -> set[str]:
    """The repo paths among a command's words, its options and their values left out."""
    valued = VALUED.get(program, set())
    found, skip = set(), False
    for w in words:
        if skip:
            skip = False
            continue
        if w == "--":
            continue
        if w.startswith("-"):
            skip = w in valued
            continue
        if (p := reader.in_repo(w, cwd)) is not None:
            found.add(p)
    return found


def _after_pattern(words: list[str], program: str) -> list[str]:
    """A grep's, sed's or awk's words after its pattern or script: none is taken if -e or -f gave it."""
    valued = VALUED.get(program, set())
    given = any(w in ("-e", "-f") or w.startswith(("-e", "-f", "--regexp", "--file")) for w in words)
    if program in ("awk", "gawk"):
        given = any(w == "-f" for w in words)
    out, skip, taken = [], False, given
    for w in words:
        if skip:
            out.append(w)
            skip = False
            continue
        if w.startswith("-"):
            out.append(w)
            skip = w in valued
            continue
        if not taken:
            taken = True
            continue
        out.append(w)
    return out


def _git(reader: _Reader, words: list[str], cwd: str) -> frozenset[str]:
    """What a git command reads: diff, blame and grep show file text."""
    i = 1
    while i < len(words) and words[i].startswith("-"):
        if words[i] == "-C" and i + 1 < len(words):
            cwd = posixpath.normpath(posixpath.join(cwd, words[i + 1]))
            i += 2
            continue
        i += 2 if words[i] in ("-c", "--git-dir", "--work-tree") else 1
    sub, rest = (words[i], words[i + 1 :]) if i < len(words) else ("", [])
    if sub == "diff":
        if any(w in DIFF_NAMES_ONLY for w in rest):
            return frozenset()
        named = _paths(reader, [w for w in rest if "..." not in w and not re.fullmatch(r"[0-9a-f]{7,40}|HEAD\S*", w)],
                       "git", cwd)  # fmt: skip
        return frozenset(named) if named else frozenset({ALL_CHANGES})
    if sub == "blame":
        return frozenset(_paths(reader, rest, "git", cwd))
    if sub == "grep":
        return frozenset(_paths(reader, _after_pattern(rest, "grep"), "git", cwd))
    return frozenset()


def _python_runs(args: list[str]) -> tuple[str, list[str]]:
    """What a python command runs, and the words its tests are named in: (TESTS, …) for a test module, (CODE, [])
    for a script, -c, stdin or a module of the project's, ("", []) for a tool or a mere --version."""
    i = 0
    while i < len(args):
        a = args[i]
        if a == "-m" and i + 1 < len(args):
            module = args[i + 1]
            if module in TEST_MODULES:
                return TESTS, args[i + 2 :]
            return ("" if module.split(".")[0] in TOOL_MODULES or module in TOOL_MODULES else CODE), []
        if a.startswith("-m") and len(a) > 2:
            return _python_runs(["-m", a[2:], *args[i + 1 :]])
        if a in ("-c", "-") or a.startswith("-c"):
            return CODE, []
        if a in ("--version", "-V", "-h", "--help"):
            return "", []
        if a.startswith("-"):
            i += 2 if a in ("-W", "-X", "-Q") else 1
            continue
        return CODE, []  # a script
    return CODE, []  # stdin: a heredoc or a pipe


def _command(reader: _Reader, words: list[str], piped: bool) -> list[Command]:
    """The commands a simple command's words make: one, or those of the line a `bash -c` runs; a `cd` changes the
    reader's folder and makes none."""
    words = _unwrap(words)
    if not words or words[0] in SKIPPED or words[0].startswith("-"):
        return []
    program = posixpath.basename(words[0])
    cwd = reader.cwd
    if program in ("cd", "pushd"):
        target = next((w for w in words[1:] if not w.startswith("-")), None)
        reader.cwd = "/root" if target is None else posixpath.normpath(posixpath.join(cwd, target))
        return []
    if program in SHELLS:
        if "-c" in words[1:]:
            i = words.index("-c")
            if i + 1 < len(words):
                return list(_read(words[i + 1], reader).commands)
            return []
        script = next((w for w in words[1:] if not w.startswith("-")), None)
        return [Command(tuple(words), cwd, CODE if script else "", piped=piped)]
    runs, reads, targets = "", frozenset(), frozenset()
    if program in TEST_RUNNERS:
        runs, targets = TESTS, frozenset(_paths(reader, words[1:], "pytest", cwd))
    elif PYTHON.match(program):
        runs, rest = _python_runs(words[1:])
        if runs == TESTS:
            targets = frozenset(_paths(reader, rest, "pytest", cwd))
    elif program == "coverage" and len(words) > 1 and words[1] == "run":
        runs, rest = _python_runs(words[2:])
        if runs == TESTS:
            targets = frozenset(_paths(reader, rest, "pytest", cwd))
    elif program == "git":
        reads = _git(reader, words, cwd)
    elif program in READERS:
        reads = frozenset(_paths(reader, words[1:], program, cwd))
    elif program in PATTERN_FIRST:
        in_place = program == "sed" and any(w == "-i" or w.startswith(("-i", "--in-place")) for w in words[1:])
        if not in_place:
            reads = frozenset(_paths(reader, _after_pattern(words[1:], program), program, cwd))
    elif program == "make" or program not in NOT_RUNS:
        runs = CODE
    return [Command(tuple(words), cwd, runs, reads, targets, piped)]


def _read(text: str, reader: _Reader) -> ShellLine:
    text, substituted = _substitutions(_strip_heredocs(text))
    commands: list[Command] = []
    for inner in substituted:  # they run before the command they're in
        commands += _read(inner, _Reader(reader.cwd, reader.repo)).commands
    tokens, problem = _tokens(text)
    for words, piped in _simple_commands(tokens):
        commands += _command(reader, words, piped)
    return ShellLine(tuple(commands), problem)


def read_shell(command: str) -> ShellLine:
    """A shell call's command line, as the rule reads it."""
    return _read(command, _Reader(REPO, REPO))


# A failure in pytest's or unittest's output: a summary with failed tests or errors, a FAILED or ERROR result line, an
# interrupted collection, or unittest's FAILED (failures=…, errors=…)
FAILURE = re.compile(r"\b[1-9]\d* (failed|errors?)\b|^(FAILED|ERROR)\b|^!+ Interrupted: |^FAILED \((failures|errors)=",
                     re.MULTILINE)  # fmt: skip


def saw_test_failure(line: ShellLine, output: str, exit_code: int | None) -> bool | None:
    """Whether a shell call that ran tests saw one fail: its output says so, or its exit code is not 0 and the test
    run was the line's last command, not piped (the exit code is the last command's only). None if it ran no tests."""
    runs = line.test_runs
    if not runs:
        return None
    if FAILURE.search(output):
        return True
    last = line.commands[-1]
    return bool(exit_code) and last.runs == TESTS and not last.piped
