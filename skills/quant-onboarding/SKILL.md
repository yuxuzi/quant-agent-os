---
name: quant-onboarding
description: Get a dataset ready to serve through the Quant-Agent-OS MCP server: scan it with check_dataset, explain the drafted quality rules and each proposed fix, and dry-run the rules until the gate passes. Use when the user wants a dataset checked, cleaned, onboarded, or made ready to serve.
license: MIT
compatibility: Needs the Quant-Agent-OS MCP server (`qaos serve`) with the analytics toolset and a dataset store.
metadata:
  min-server-version: "1.0.9"
---

# Onboarding a dataset

`check_dataset` is read-only. You scan and propose; the user decides and saves. Nothing you do
changes what is served: only a rules file the user saves, and names in the mapping file's
`quality` key, does.

1. **Scan.** Call `check_dataset` with the dataset id and its `kind` (`returns`, `prices`, or
   `weights`). A finding that says the values look like levels means the kind is wrong: check
   again as `prices`, and fix nothing.
2. **Propose.** Explain the `findings` and the `draft`. The draft turns on only structural fixes,
   which follow from the table alone. Each of the `proposals` is a semantic or lossy fix with its
   `evidence`; it changes what numbers mean or invents and discards values, so present it as a
   question for the user, never as a default. `unanswered` checks have no fix: report them.
3. **Verify.** Call `check_dataset` again with `rules` set to the draft, edited as the user
   decides. A semantic or lossy fix runs only when the rules' `allow` names its class. Report
   `dry_run.gate`, each failed check in `gate_checks` with its `reasons`, `cells_changed`, and the
   `changes` shown. A passing gate says the fixes did what they claim, not that they are right.
4. **Approve.** The user saves the rules as `quality/<dataset>.toml` and adds
   `quality = "quality/<dataset>.toml"` to the dataset in the mapping file, then runs
   `qaos mapping check`. Show the text; never write either file yourself.
5. **Serve.** The mapped store applies the saved rules on every read; the source never changes.

The tool shows at most 20 findings and changed cells; the counts are complete. Report numbers as
the tool gives them.
