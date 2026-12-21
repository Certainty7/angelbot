# 0003: Explicit Member Memory Without Passive Profiling

AngelBot builds no behavioral user dossiers and extracts no inferred attributes from member chat logs; durable personal notes come solely from explicit `/memory pin` calls, are cleared by `/memory forget` or `/data delete`, and enforce suppression via an **Opt-Out Tombstone** checked inside SQL `INSERT`/`UPDATE` statements.

- **Considered Options:** Passive LLM fact mining into `user_profile` or application-layer opt-out checks before DB calls. Passive profiling conflicts with platform user-profiling restrictions, and pre-call checks race against in-flight replies and background summarizers.
- **Consequences:** Members retain full control over what is stored, background writers fail closed after erasure, and legacy profiling tables (`user_profile`, `user_dossier`) remain emptied by migrations strictly for backward compatibility with older database files.
