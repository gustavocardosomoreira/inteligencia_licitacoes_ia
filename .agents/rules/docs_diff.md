# Documentation Edit Rule

When modifying existing documentation files (`docs/`, `*.md`, roadmap, and architecture notes) in this project:
- **Prefer Diffs**: Always use `replace_file_content` or `multi_replace_file_content` to make focused diff edits rather than overwriting full file contents with `write_to_file`.
- **Preserve Structure**: Keep unrelated sections, headers, and historical entries intact unless explicitly asked to prune them.
