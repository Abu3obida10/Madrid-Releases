"""Load a lane module from this directory, not from wherever the process happens to run.

Owner 2026-12-09 14:35 Cairo (parent). The lane runs as `cd /tmp && python3 build_dataset.py`, and running a script
puts its own directory first on sys.path - so a bare `import name_script` loads /tmp/name_script.py, an older copy,
while the copy beside this file is the one that ships. That is the same defect as a tool that runs not being the tool
that publishes: the file that executes has to be the file in the repo.

`name_script` and `lineup_ids` are loaded by their own path for that reason.

2026-12-10: the lane no longer keeps a second copy of a module the repo already has. `listing_ttl` and `lineup_carry`
were byte-identical to `scripts/` and only resolved here by sys.path order, and the repo carried a second
`lineup_names` under `scripts/` that nothing imported - the drift `build_dataset` had to comment around. Both copies
are gone. There is one copy of each name now: the lane's own modules live here, everything else is the repo's `scripts/` directory, which `build_dataset`
appends to sys.path before it imports. `tests/test_no_module_lives_in_both_dirs.py` fails if a name appears in both
places again.
"""
import importlib.util
import os

LANE_DIR = os.path.dirname(os.path.abspath(__file__))


def lane_module(name):
    """The module at <this directory>/<name>.py, loaded by path and not by sys.path order."""
    path = os.path.join(LANE_DIR, name + '.py')
    spec = importlib.util.spec_from_file_location('lineups_lane_' + name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module
