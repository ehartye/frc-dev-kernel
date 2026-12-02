# Contributor rules

Short rules for people and coding agents who change this library. The reasons are in [DESIGN.md](DESIGN.md).

## Keep it lean

- No module over **600 lines**. No function over **120 lines**. No circular imports. Tests enforce the first two.
- One small module does one job.
- The core uses the standard library only; that includes reading data logs. Each optional feature that needs more
  (NetworkTables) declares an extra in `pyproject.toml`. Only that feature's module may import it.
- Scope is **build, test, simulate and inspect robot code, and reach a robot to find it, pull its logs and deploy to it**
  (DESIGN.md section 2). Do not add design measurement, game rules, review pages or go-forward verdicts. Other tools own those.

## Keep it neutral

- No game, season, team or project names. No team numbers. No paths from anyone's machine. No mention of any agent plugin.
- WPILib years and image tags are inputs from the robot project, never constants in this library.
- Fixtures are invented: a made-up robot project, not a copy of a real one.
- Do not import a consumer project, and do not write code that only one consumer needs.

## Robot operations

- Deploy only when the caller passes the target team number to confirm it, and say what is going where before starting.
  Refuse uncommitted changes unless the caller allows them, and record it.
- Never enable, disable or drive a robot. Never change firmware or the robot's operating-system image.
- Pulling logs from a robot only reads.

## Know the period

- The library is in the **settling** period: breaking changes are allowed and expected.
- Do not add compatibility shims, deprecation paths or version gates during settling.
- Version and commit are information only. Never read them back to allow or refuse work.
- Consumers install from `main`.

## Tests

- Every test names **the failure it catches** in its docstring.
- Every kind of check has a **control**: a test showing the check can fail.
- Keep the suite fast.
- Run: `python -m unittest discover -s tests -t .`

## Git

- Never commit on `main`. Work on a feature branch, in a worktree.
- Small pull requests. Squash-merge when checks pass.
- Write plainly: short sentences, and explain any word a high-school student would not know.
