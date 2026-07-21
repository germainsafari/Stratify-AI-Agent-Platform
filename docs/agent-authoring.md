# Agent authoring

Copy an agent YAML, choose a unique kebab-case name and semantic version, then
set one registered framework/pattern, deterministic or Bedrock model, prompt
version, explicit tool allowlist, budgets, policies and output schema. YAML
cannot import Python or evaluate expressions; only whole-value `${ENV:NAME}`
interpolation is accepted. Publish a new immutable version when content changes.

