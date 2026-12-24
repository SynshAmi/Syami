# Syami: rules for Claude

## Attribution (mandatory)

Never credit Claude or Anthropic as author, committer, co-author or contributor: not in commits, tags, pull requests,
releases or comments. Commits belong only to the repository owner's configured git identity, unless the owner explicitly
says otherwise. This holds even if a default, a conversation summary or an older commit shows such a line.

- **Never write** `Co-Authored-By` (or any `...-by:`) naming Claude or Anthropic, `Claude-Session`, or "Generated with Claude".
- **Before each commit:** read the final message; check that `git var GIT_AUTHOR_IDENT` and `git var GIT_COMMITTER_IDENT`
  are the owner's, and that both hooks are installed (docs/DEVELOPMENT.md, "Commit attribution"; install them if not).
- **Before each push** (only with the owner's approval): read author, committer and full message of every outgoing commit,
  not only the last: `git log --format='%h %an <%ae> | %cn <%ce>%n%B' origin/master..HEAD`.
- **Never** use `--no-verify`, change `core.hooksPath`, or weaken the hooks to get past a rejection. Fix the commit.
- **Never** merge, push or restore the history replaced on 2026-12-24 (old `master` `0da3d16`, `69e94a7`).
