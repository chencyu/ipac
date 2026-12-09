# Screening Commits for Privacy Leaks

Everything entering a commit—the staged diff (code, comments, documents, notes, tests, configs) and the commit message—passes this screen before `git commit`. Local working-tree artifacts remain free until staged.

## Core law

1. **Reproducibility.** A fact belongs in a commit when it belongs to the project itself or can be reproduced by any independent developer in a clean environment. Anything that points back to a specific person, machine, private organization, or single run is a leak.
2. **Visibility boundary.** Judge against the repository's audience: public repositories use the public boundary; internal repositories use shared organizational infrastructure. Personal hosts, accounts, local directory layouts, and unrelated projects are leaks under every boundary.
3. **Minimal disclosure.** Retain a reproducible environment fact (OS, architecture, tool version) only when it affects the claim, behavior, or reproduction.

## Categories

| Category | Private origin (screen out) | Project or reproducible fact (keep) | Rewrite |
| --- | --- | --- | --- |
| **Identity and people** | Local OS username, real name, personal or work email, internal handle, colleague or client name | Project-mandated attribution or license headers (`CODEOWNERS`, copyright notices); public RFC, paper, or upstream maintainer citations | Omit or use role terms (maintainer, caller); use typed placeholders in examples (`<user>@example.com`, `<reviewer>`, `$manager`) |
| **Paths and filesystem** | Absolute local paths containing drive letters, usernames, expanded home directories, or parent workspace layout (`D:\real-projects\...`, `C:/Users/realname/work/...`); personal tool install paths | Repository-relative paths (`src/auth.py`); standard abstract paths (`~/.config/...`, `%APPDATA%\...`, `/etc/...`) | Rewrite to repository-relative paths or standard variables/placeholders (`<repo-root>/...`, `$HOME/...`, `%USERPROFILE%\...`) |
| **Hosts, networks, and infrastructure** | Hostnames, private LAN IPs (`10.x`, `172.16-31.x`, `192.168.x`), personal public IPs, MAC addresses, private domains, proxies, registries, VPN names, cloud account/tenant/subscription IDs, internal ticket or system URLs | Loopback and documentation-reserved addresses (`localhost`, `127.0.0.1`, `example.com`, RFC 5737 `192.0.2.x`); public service and repository URLs; project-specified ports and protocols | Substitute semantic placeholders (`<internal-registry>`, `<proxy>:<port>`); drop unreachable internal links and keep only the technical issue |
| **Credentials and runtime IDs** | API keys, tokens, cookies, auth headers, private keys, connection strings with credentials, webhook URLs, session/request/trace IDs, hardware serials, live UUIDs | Target repository public commit SHAs and issue/PR numbers; synthetic example values (`<API_KEY>`, `dummy-token`) | Omit, or replace in full with semantic or format-typed placeholders (`<uuid4>`, `<sha256>`) |
| **Platform and environment** | Unrelated personal hardware inventory, non-project personal toolchain setups, local-timezone timestamps (`+08:00`) | Reproducible conditions required by the project or reproduction: OS and version (`Windows <N>`, `Ubuntu <N.M>`), CPU architecture (`x64`, `arm64`), runtime/tool versions (`Python 3.xx`, `PowerShell <N>`), CI specs, and hardware class when performance- or hardware-dependent | Keep only the level needed to reproduce on a clean machine; use UTC dates when a time bound is required |
| **Private context and field data** | Unrelated local repositories or client names, undisclosed business logic or internal codenames, real user or production logs, payloads, and PII, private chat or email excerpts | Minimal synthetic reproducers; sanitized error messages and stack traces stripped of local paths and sensitive arguments | Preserve the trigger condition and symptom in a minimal synthetic input stripped of its real-world source |

## Rewrite order

When a staged diff or commit message contains a private-origin detail, resolve it in this order:

1. **Omit** details that carry no weight for understanding or reproducing the change (local path prefixes, hostnames, local timezones).
2. **Generalize** environment-dependent findings to the reproducible level (e.g., `Windows <N> x64`, `Python 3.xx`).
3. **Placeholder or synthesize** when structure itself is the point (path shapes, config formats, failing inputs).

## Gate

Confirm both checks on the staged diff and commit message before `git commit`:

- **Clean-machine test:** An independent reader on a clean machine can verify every path, command, environment condition, and reference without inferring any specific person, local setup, or private organization.
- **Necessity test:** Every retained environment detail affects the conclusion or reproduction.
