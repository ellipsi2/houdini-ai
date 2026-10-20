---
name: probe-compare
trigger: When two or more ways to build something are plausible and docs do not settle which works, or an attempt failed and the cause is unclear
---
Propose, probe, compose (task-level recursion, from Harness²), inside the user's live session:

1. Propose 2-3 concrete candidates that differ in one decision only (node choice, parm mode, VEX vs
   SOP, order of operations). Write down what observable result would tell them apart (counts,
   attributes, bbox, errors, a viewport capture).
2. Probe each with houdini_probe: `code` builds the candidate, `evidence` returns what you need to
   compare (e.g. `_hai_inspect(path)` from houdini_tools, attribute values, bbox, cook time). The
   probe is undone afterwards, so the scene is unchanged; check `reverted: true` in the result.
   Probes leave no nodes, so put everything the evidence needs inside the probe's `code`.
3. Compose: pick by the evidence, not by which looks more elaborate. If candidates are close, prefer
   the plainer network. Then build the chosen one for real with houdini_exec and verify with
   houdini_inspect.
4. In your reply, state the contrast that decided it (e.g. "scatter::2.0 with relaxpoints kept
   1000 pts, 1.0 gave 997").

Limits: undo does not revert files written to disk, renders, caches or changes made outside Houdini's
undo system; keep probes to node-network edits.
