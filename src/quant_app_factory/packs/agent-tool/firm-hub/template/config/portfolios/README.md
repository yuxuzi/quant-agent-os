# Portfolio specifications

A portfolio holds strategies at policy weights, with its rebalancing, cash, fees, and lag. Write one TOML
file per portfolio here, and read it with the reviewed code in `{{ hub_prefix }}-sim`; a specification names
the strategies it holds from the store, and never holds a formula or a path to code.

Nothing in this folder is read until a project asks for it, and no example numbers belong here: the firm
writes its own, and the review of each one is its record.
