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
