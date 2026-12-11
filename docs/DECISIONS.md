# Design decisions

- **Source isolation.** The selected checkout has an unborn Git branch and all application source files are untracked. The upgrade captures those files in a separate Git repository on the same workspace. This preserves the original checkout and supports ordinary diffs and rollback.
- **Additive persistence.** Occurrence connections and automation revisions extend SQLite storage. Original track and legacy transition rows keep their meanings. The original database is read through SQLite's read-only mode for the preservation snapshot.
- **Offline automation.** The editor auditions a bounded local WAV rendered by the same evaluator that owns timeline and DSP. This makes timing inspectable and retains the existing manual player without imposing a new model service.
