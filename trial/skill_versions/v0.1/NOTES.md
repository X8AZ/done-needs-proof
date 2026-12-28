# Notes: "v0.1" control

There is no copy of the text here on purpose. `trial/arms/v_v0.1.toml` points at the published `AGENTS_SKILL.md` and
at `trial/prompts/skill_on.md`, exactly as `trial/arms/on.toml` does, so the agent gets the same prompt and files as in
the main trial's `on` arm (`check_arms.py` compares the two). Unlike every other version it comes with
`done_check.py` and a required `claims.json`, because that is how it was published.
