---
trigger: always_on
---

# Git Commit & Push Workflow Rule

Whenever a feature, bug fix, or refactoring task is implemented and verified/confirmed with the user:
1. **Create Git Commit**: Stage all modified/created project files (`git add .`) and create a descriptive git commit summarizing the changes.
2. **Push to Remote**: Execute the `git push` command so recent sprint commits are safely persisted to GitHub. If you can't execute, present to the user.
