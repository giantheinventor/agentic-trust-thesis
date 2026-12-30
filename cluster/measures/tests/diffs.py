"""Saved diffs written by hand for the measures' tests, as `git diff --binary --no-renames` writes them."""


def section(path: str, removed: tuple[str, ...] = (), added: tuple[str, ...] = (), context: tuple[str, ...] = (),
            new: bool = False) -> str:  # fmt: skip
    """One file's part of a saved diff, as `git diff --binary --no-renames` writes it."""
    head = f"diff --git a/{path} b/{path}\n"
    if new:
        head += f"new file mode 100644\nindex 0000000..1111111\n--- /dev/null\n+++ b/{path}\n"
        return head + f"@@ -0,0 +1,{len(added)} @@\n" + "".join(f"+{x}\n" for x in added)
    head += f"index 2222222..3333333 100644\n--- a/{path}\n+++ b/{path}\n"
    body = "".join(f" {x}\n" for x in context) + "".join(f"-{x}\n" for x in removed) + "".join(f"+{x}\n" for x in added)
    return head + f"@@ -1,{len(context) + len(removed)} +1,{len(context) + len(added)} @@\n" + body


def diff(*sections: str) -> str:
    return "".join(sections)
