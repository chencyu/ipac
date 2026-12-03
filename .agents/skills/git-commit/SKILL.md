---
name: git-commit
description: "Must load before writing a git commit message, staging changes, or splitting commits. Do not write commit messages without this skill."
user-invocable: false
---

# Git Commit

A commit is read later by someone inspecting history: scanning `git log`, arriving from `git blame` on one line, or landing on it at the end of a `git bisect`. They hold its diff. The commit gives them one change they can understand, review and revert on its own, and a message carrying what the diff cannot show. This run turns the changes the user asks to commit into such commits. The agent drives each step; the user decides the constraints and rejected alternatives behind changes the session did not see made, and any `Signed-off-by` in their name.

1. **List the hunks.** `git status` and `git diff HEAD` show every change since the last commit, staged or not, untracked files in `git status` only. To split a commit, first bring its changes back to the working tree: `git reset HEAD~` while it is the tip, after a rebase stopped at it with `edit` when it sits deeper. Its message is evidence for step 2. Done when every hunk is on the list.
2. **Recover the why of each hunk.** The account of a hunk is the property it establishes, restores or removes, and the evidence for it. A hunk the session observed, reasoned about or produced is accounted for from the session: the request or symptom that started the work, the constraints and corrections the user imposed, and the approaches abandoned. Done when every hunk has an account.

   | Symptom | Read |
   | --- | --- |
   | A hunk the session did not observe, reason about or produce | [infer.md](references/infer.md) |

3. **Group the hunks into commits.** A commit is one logical change: hunks whose accounts serve one property go together, and cleanup unrelated to that property is a commit of its own. Each commit leaves the tree buildable, runnable and testable without the commits after it; a group that cannot is restructured, so that what it needs lands in an earlier commit, or the two groups become one. Accept a group when it makes the project strictly better in one clear, self-contained way and a reviewer reads it in about five minutes; otherwise split it, or rethink the change. Done when every hunk sits in one group, and the groups stand in the order they build in.
4. **Stage one commit and reconcile.** Stage the group: `git add <path>` for whole files, and `git apply --cached <patch>` with a patch holding only its hunks for part of a file, since `git add -p` waits on a terminal. `git diff --cached` is now the record of what the commit holds; set the account beside it. Each claim of the account shows in the staged diff; a claim it does not show moves to the account of the commit whose diff does. Each staged change is explained by the account; a change it does not explain is unstaged with `git apply --cached -R <patch>` or `git restore --staged <path>`, and goes to the commit it belongs to. Gate: both directions hold.
5. **Write the message** from the account, per [message.md](references/message.md).
6. **Ask for sign-off.** A project whose history carries `Signed-off-by:` trailers, or whose contributing guide asks for them, certifies the Developer Certificate of Origin (DCO) with them. Each author in the chain of the change adds one `Signed-off-by: Name <email>`, last among the trailers, and only on that author's explicit agreement, since the line certifies in their name. Ask the user, and wait for their reply; `git commit -s` appends the line for the configured `user.name` and `user.email`.
7. **Commit.** `git commit -F <file>` records the message exactly as written. Steps 4 to 7 repeat for each group, in order.
8. **Verify each commit.** `git rebase --autostash --exec "<build and test command>" <base>`, with `<base>` the commit the new series sits on, checks out each new commit in turn and runs the command there, stopping at the first that fails; the uncommitted rest of the working tree is set aside and restored. A commit that fails is restructured per step 3. Done when every commit passes.
