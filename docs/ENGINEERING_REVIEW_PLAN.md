# Open backlog and questions

What is still open. How the system works is in [architecture.md](architecture.md), and why is in
[decisions/](decisions/). Finished plans are in [plans/archive/](plans/archive/), including
[the earlier engineering plan](plans/archive/engineering-plan.md), which defines the `B-` backlog ids
but is historical; current product direction is in the architecture and accepted decisions.
Earlier release plans, all finished, are archived: [0.3.0, ready for a first pilot](plans/archive/pilot-ready-release.md),
[templates as starting points](plans/archive/templates.md), [0.8.0, a pilot at a mock multi-asset
fund](plans/archive/proposals-0.8.md) (which also carries the earlier proposals as a backlog),
[Quant Toolbox as one library](plans/archive/quant-toolbox.md), [1.0](plans/archive/release-1.0.md),
and [the 1.0.2 patch](plans/archive/release-1.0.2.md).

[1.0.4: prove the data mapping](plans/release-1.0.4.md) was released on 2026-12-09; [1.0.5](plans/release-1.0.5.md) (proposed 2026-12-10) fixes what the census's 50 funds found in it, before 1.1; 1.1 waits for the owner's decision, from its measurements, that the mapping holds; [the 1.1 plan](plans/release-1.1.md) adds a harness for the loops clients run. Open Quant Toolbox plans: [reports](plans/quant-toolbox-reports.md)
and [evolution](plans/quant-toolbox-evolution.md). [The real-paper evaluation](plans/real-corpus-eval.md)
is a standing measurement record.

## Open backlog

| Item | State | Next step |
| --- | --- | --- |
| Data mapping and first-use path (1.0.4 preview, then 1.1; [decision 0037](decisions/0037-a-standard-data-model-by-mapping.md)) | The standard table model is in Quant Toolbox, but the mapping layer and `MappedDatasetStore` still need cross-fund proof. Mock funds report 240–500 lines of repeated dataset-store plumbing | Follow [the 1.0.4 plan](plans/release-1.0.4.md): a mapping preview with its checks, measured for code and setup time at Corvane and Sablecroft; the promised file, commands, and names are built for 1.1 (C1, C2); 1.1 still ships only on the owner's decision from 1.0.4's measurements |
| Name availability (B-22) | All names are provisional | Check names before any public launch |
| Dataset limits | 20 MB, 200,000 rows, and 500 columns may be small for a firm's data | Decide with a real use |
| Hosted embedders | No measured score floor (still 0.2), so off-topic questions can return passages | Measure one if a user chooses hosted embeddings |
| Local embedding model | Not pinned to a file hash. CI runs a fake model, because `local-embeddings` is not in `all`; the real model ran locally on Python 3.13 | Pin the model; add a CI job if it becomes a default |
| Pilot follow-ups | Deferred by the 0.3.0 plan until a real deployment shows what is needed: reusable entitlement adapters, per-document access, a support bundle, a published image, and slow tools in a killable process (F-2) | Learn from the first pilot |
| Security findings F-2, F-3, F-4 | Partly fixed or accepted for now | See [security-review.md](security-review.md) |

## Waiting for a named design partner

Not started, and each needs a user asking for it: market-data connectors, an LLM extractor, `.ipynb` or
`.docx` loaders, and any model provider. `run_backtest` as a platform tool remains deferred. OAuth sign-in
left this list and is built as an opt-in feature ([decision 0028](decisions/0028-oauth-sign-in-on-a-firms-server.md)).
Decision 0016 closes server-side synthesis, spec drafting, and code generation (B-12, B-15, B-16, and B-20)
until a design partner asks for them.

## Open questions

Question numbers are the ones used in the earlier plan.

- **O-11:** When `factory.toml` moves to Core, and whether a keychain backend is added, are decided by the
  second product that needs those settings.
- **O-12:** Will pytemplate-uv's roadmap include generic pack authoring that `template fork` can delegate
  to? That is tracked in pytemplate-uv's repository.
