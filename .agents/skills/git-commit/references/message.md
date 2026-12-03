# Writing the Commit Message

The message is read by someone inspecting history, who holds the diff: in `git log --oneline` they see the subject among its neighbours; arriving from `git blame` on a line, they ask why it reads as it does; landing on the commit at the end of a `git bisect`, they ask what it meant to do. The message carries what the diff cannot show, drawn from the commit's account. As a text that outlives the conversation, it passes the contract of skill `semantic-writing` while drafted and its audit before `git commit`.

## Subject

`subsystem: description`, in the imperative, with no trailing period. The subsystem is the prefix this project's history already gives these paths: `git log --oneline -- <path>` shows it. The description names the change itself, so that a reader scanning `git log --oneline` finds it there. It aims at 50 characters and stays within 72.

## Body

After one blank line, wrapped at 72 characters, the body states the parts the account supports, in this order:

1. the property the change establishes, restores or removes;
2. the concrete symptom that exposed the gap: the input or state, and what it did;
3. why the prior state violated the property;
4. why this diff closes the gap correctly, within the constraints imposed and against the approaches abandoned;
5. the risks or trade-offs the change accepts.

## Trailers

After one more blank line come references that still resolve when history is read: `Fixes:` with the commit that introduced the problem, in the form `git log -1 --abbrev=12 --format='%h ("%s")' <commit>` prints; `Closes:` with the tracker issue the change resolves. `Signed-off-by:` lines, where step 6 of `SKILL.md` adds them, come last.

```text
config: reject empty keys in section headers

Every section header names the table its entries are stored in, so a
header holds a non-empty key. `load("[]\nx = 1")` stored `x` under an
empty key, where `get("x")` never finds it, and reported no error.

The header check looked only for the closing bracket, so `[]` passed.
It now requires at least one key character and raises `ConfigError`
at the header's line, as other malformed headers do.

Files that used `[]` as an implicit root section now fail to load.

Fixes: 3e5c0d2a91f4 ("config: parse section headers in one pass")
Closes: #1234
```

After the commit, `git log -1` shows the message as the history reader sees it; `git commit --amend -F <file>` revises it while the commit is the tip.
