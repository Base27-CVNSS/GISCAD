"""Local diagnostics with no CAD calls or circuit mutation."""
from importlib.util import find_spec
import shutil
import sys
from tempfile import NamedTemporaryFile

from . import capabilities, supervisor


def inspect(workspace, year=None):
    installed = capabilities.installed_windows()
    registered = capabilities.com_registration()
    dependencies = {name: find_spec(name) is not None for name in ("ezdxf", "pypdf", "PIL", "win32com")}
    try:
        with NamedTemporaryFile(dir=workspace, prefix=".omnicad-doctor-") as f:
            f.write(b"write test")
            f.flush()
        writable = True
        write_error = None
    except OSError as exc:
        writable = False
        write_error = str(exc)
    conflict = None
    try:
        capabilities.require_registered_year(year, registered)
    except capabilities.VersionConflict as exc:
        conflict = str(exc)
    state = supervisor.default_state()
    return {
        "python": sys.version.split()[0], "interpreter": sys.executable, "platform": capabilities.platform_name(),
        "dependencies_present": dependencies, "poppler_available": shutil.which("pdftoppm") is not None,
        "workspace_writable": writable, "workspace_error": write_error,
        "installed": [host.report() for host in installed], "com_registration": registered.report(),
        "running_instance": {"status": "not_probed"}, "version_conflict": conflict,
        "circuit_present": (state / "circuit.json").exists(),
        "interrupted_job_present": (state / "native-in-progress.json").exists(),
        "native_verified": False,
    }
