# prompts

Every agent prompt lives here, versioned, never embedded in code (CLAUDE.md
section 8). Suggested convention as M1+ services add prompts:

```
prompts/
  <service_name>/
    v1.md
    v2.md
```

Code references the active version explicitly (no implicit "latest").

## ANEW workflow prompts

The top-level files (`spec.md`, `plan.md`, `build.md`, `review.md`, `verify.md`, `adr.md`,
`bootstrap.md`, `clarify.md`, `upgrade.md`) and `recovery/` belong to the ANEW process
(`AGENTS.md`), not to any service. Service prompts stay in `<service_name>/` subfolders.
