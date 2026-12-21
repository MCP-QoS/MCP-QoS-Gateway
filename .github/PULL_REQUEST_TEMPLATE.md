<!-- Thanks for contributing to MCP-QoS! -->

## What & why
<!-- The problem this solves and a short summary of the change. -->

## Type
- [ ] Bug fix
- [ ] New feature / mechanism
- [ ] New experiment or backend
- [ ] Docs
- [ ] Refactor / infra

## Verification
<!-- MCP-QoS's ground rule: never fabricate data; verify with the gates. -->
- [ ] `make smoke` passes (Gate G0).
- [ ] If this affects measured behaviour, I re-ran the relevant gate (`make e6|e7|e9|e13|e15`) and
      pasted the before/after output below.
- [ ] If this touches the Lab UI: `cd lab/web && npx tsc --noEmit && npm run build` passes.
- [ ] Figures/tables (if changed) were regenerated from data via `make figures` / `make paper`.

## Before / after (for measured changes)
```
<!-- gate output -->
```

## Notes for reviewers
<!-- Anything non-obvious; honest limitations of the change. -->
