"""Load a lane module from this directory, not from wherever the process happens to run.

Owner 2026-12-09 14:35 Cairo (parent). The lane runs as `cd /tmp && python3 build_dataset.py`, and running a script
puts its own directory first on sys.path - so a bare `import name_script` loads /tmp/name_script.py, an older copy,
while the copy beside this file is the one that ships. That is the same defect as a tool that runs not being the tool
that publishes: the file that executes has to be the file in the repo.

`name_script` and `lineup_ids` are loaded by their own path for that reason. The other shared names are deliberately
left on the work directory's copies, because the repo's `lineup_names` has no `sync_rows` and swapping it would
change the lane silently.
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
