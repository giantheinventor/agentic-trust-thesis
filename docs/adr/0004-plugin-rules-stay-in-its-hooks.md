# The protocol plugin keeps its rules in its OpenCode hooks

The protocol plugin (`cluster/bundle/plugin/protocol.js`, `returns.js`) checks each rule in the OpenCode hook that gives it the fact the rule needs:
- when the frontier agent calls the task tool: one handover at a time, the brief template and contract tests first;
- when OpenCode reports a subagent's session: whose session it is;
- when a handover ends: the return, the lift of the edit lock and the approval rounds.

The architecture review of 2026-12-02 proposed a handover ledger instead: the decisions in one module that knows nothing of OpenCode, with the hooks only passing facts in and carrying the answer out. We kept the hooks (2026-12-05), for three reasons:
- **Few changes are left.** A ledger pays off on later rule changes, but every plugin ticket is done, and the protocol freezes after the pilot.
- **The tests already go through the plugin's real interface.** The plugin's laptop tests drive its six hooks with a stand-in OpenCode. The hard bugs so far were in the timing between hooks, not in the decisions: a task call checked again after git answered, or a subagent's session known from OpenCode's event, from the call's `task_id` or only from its return. A ledger tested on its own wouldn't cover that timing, so the hook tests would stay anyway.
- **The cost comes at the wrong time.** It would rewrite the code every trial runs, right before the pilot, with no change in what the plugin does.

Reopen this if a later study changes the protocol, with new rules or new variants.
