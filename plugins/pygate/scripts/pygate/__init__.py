"""pygate: the library behind the hook and command scripts in ../.

Python 3.9+, standard library only: the scripts run on users' macOS and
Linux machines with whatever python3 is on PATH. The entry scripts import this
package directly (their directory is on sys.path); nothing is installed.

Modules, from the bottom up:
  hookio   hook input/output (stdin JSON, exit codes, messages)
  project  what the repo is (root, OS, [tool.ruff]/[tool.ty], tests, settings)
  tools    finding and running ruff/ty/pytest (uv, .venv, PATH; pinning)
  changes  git-based change detection (fingerprints, dirty files)
  checks   Ruff, Ty, Pytest: arguments, timeouts, what exit codes mean
  state    the named state files, incl. the gate <-> rewake protocol

Exit-code contract for hooks:
  0 = ok / not applicable, 2 = block (stderr goes to Claude).
Never exit 2 because of a missing tool or an unknown environment.
"""
