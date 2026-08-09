# Git Commit & Push Workflow Rule

## Commit Granularity Guidelines

1. **Balanced Granularity**: Create git commits at meaningful functional milestones (e.g., completing a ticket, implementing a verified feature, resolving a bug, or finalizing an architectural reorganization).
2. **No Micro-Commits**: Avoid creating separate git commits for minor intermediate file edits, small prompt tweaks, or single file moves during an ongoing task.
3. **No Excessive Delay**: Do not delay committing across multiple unrelated huge features. Once a milestone or ticket is verified, commit and push.

## Workflow Execution
Whenever a meaningful feature, bug fix, ticket, or refactoring milestone is completed and verified:
1. **Stage & Commit**: Stage relevant modified/created files (`git add .`) and write a concise, descriptive commit message summarizing the milestone.
2. **Push to Remote**: Execute `git push` to safely persist the verified commit to GitHub. If you can't execute, present to the user.
3. **Link on Issue Close**: When closing an issue on GitHub, cite the responsible commit SHAs in the close comment.
