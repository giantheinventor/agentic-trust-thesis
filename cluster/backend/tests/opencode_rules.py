"""OpenCode 1.19.5's permission rules, as far as the variant configs' tests and the config check need them.

From the v1.19.5 source (tag v1.19.5): packages/opencode/src/permission/index.ts (fromConfig, evaluate, disabled) and
packages/core/src/util/wildcard.ts (match). An agent's permission map becomes a list of rules in the map's order; the
last rule that matches a call decides it; a tool whose last rule denies it as a whole is left out of the agent's tool
list. The variant configs' laptop tests (test_variant_configs.py) evaluate the configs with these, and
the config check in a container (check_config.py) holds OpenCode's own tool lists against them.

Wildcard.match is tasks/testfiles.py's match, and the tools that ask the edit permission (edit.ts, write.ts,
apply_patch.ts; Permission.disabled maps them to "edit") are parser/diffs.py's EDIT_TOOLS. A laptop test holds both to
the protocol plugin's own copies (test_protocol_plugin.py; deepening/09).
"""

from parser.diffs import EDIT_TOOLS
from tasks.testfiles import match


def rules(permission: dict) -> list[tuple[str, str, str]]:
    """An agent's permission map as OpenCode's rule list (Permission.fromConfig): (permission, pattern, action), in the
    map's order; a plain action is the pattern "*"."""
    return [(key, pattern, action) for key, value in permission.items()
            for pattern, action in (value.items() if isinstance(value, dict) else [("*", value)])]  # fmt: skip


def permission_of(tool: str) -> str:
    """The permission a tool asks: edit for the edit tools, otherwise the tool's own name."""
    return "edit" if tool in EDIT_TOOLS else tool


def evaluate(rule_list: list[tuple[str, str, str]], key: str, pattern: str = "*") -> str | None:
    """What a rule list decides for the permission key on the pattern (a path, a command, a subagent's name): the
    action of the last rule that matches (Permission.evaluate). None if no rule matches; OpenCode then asks."""
    hits = [action for p, pat, action in rule_list if match(key, p) and match(pattern, pat)]
    return hits[-1] if hits else None


def decision(permission: dict, tool: str, pattern: str = "*") -> str | None:
    """What an agent's permission map decides for one call of the tool on the pattern."""
    return evaluate(rules(permission), permission_of(tool), pattern)


def hidden(permission: dict, tool: str) -> bool:
    """Whether OpenCode leaves the tool out of the agent's tool list: the last rule naming its permission denies it as a
    whole (Permission.disabled)."""
    key = permission_of(tool)
    hits = [(pat, action) for p, pat, action in rules(permission) if match(key, p)]
    return bool(hits) and hits[-1] == ("*", "deny")


# OpenCode's own agents and their modes (agent/agent.ts). A config's agent of the same name changes the built-in one; a
# new name is a new agent, in mode "all" unless the config sets one; `disable` removes the agent.
BUILT_IN_AGENTS = {"build": "primary", "plan": "primary", "general": "subagent", "explore": "subagent",
                   "compaction": "primary", "title": "primary", "summary": "primary"}  # fmt: skip


def agent_modes(config: dict) -> dict[str, str]:
    """Every agent OpenCode has under the config, with its mode."""
    modes = dict(BUILT_IN_AGENTS)
    for name, agent in config.get("agent", {}).items():
        if agent.get("disable"):
            modes.pop(name, None)
        else:
            modes[name] = agent.get("mode", modes.get(name, "all"))
    return modes


def callable_subagents(config: dict, caller: str) -> list[str]:
    """The agents the caller's task tool offers, in name order: every agent not in primary mode that the caller's
    permission doesn't deny as the task's pattern (ToolRegistry.describeTask)."""
    permission = config["agent"][caller].get("permission", {})
    return sorted(name for name, mode in agent_modes(config).items()
                  if mode != "primary" and decision(permission, "task", name) != "deny")  # fmt: skip
