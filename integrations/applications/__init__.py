
from ...runtime.platform.capabilities import Capability, require_capability
# ----------------------------------------------------------------------------------------------------------------------
# AUTHORSHIP INFORMATION - THIS FILE BELONGS TO MARC-ANDRE VOYER HELPER FUNCTIONS CODEBASE

__author__ = 'Marc-André Voyer'
__copyright__ = 'Copyright (C) 2020-2026, Marc-André Voyer'
__license__ = "MIT License"
__maintainer__ = 'Marc-André Voyer'
__email__ = 'marcandre.voyer@gmail.com'
__status__ = 'Production'

# ----------------------------------------------------------------------------------------------------------------------
# IMPORTS

from typing import *
from pathlib import Path
import os
import subprocess
import stat
import shlex

# Common utilities
from ...runtime.platform import *
from ...runtime.diagnostics import log, Severity
from ...filesystem import files as fileUtils, directories as dirUtils

# Wrappers
from ..wrappers import cmdShellWrapper, powerShellWrapper


class App:
    def __init__(self, name):
        self.name = name


class DiskApp(App):
    def __init__(self, name, exec_path: Optional[Union[str, Path]], install_path: Optional[Path] = None):
        super().__init__(name)
        self.exec_path = exec_path
        self.install_path = install_path

    def launch(self, fully_detached: bool = False, open_console: bool = False):
        """
        Launch application.
        :param fully_detached: Launch application independently from the current process.
        :param open_console: Launch regular applications with a visible console / terminal window.
        """
        require_capability(Capability.EXTERNAL_APPLICATIONS, 'launch')
        match get_os():
            case OS.WIN:
                self.__launch_windows(fully_detached, open_console)
            case OS.MAC:
                self.__launch_macos(fully_detached, open_console)
            case OS.LINUX:
                self.__launch_linux(fully_detached, open_console)

    def __launch_windows(self, fully_detached: bool = False, open_console: bool = False):
        path_win = Path(self.exec_path)
        path_win_str = str(path_win)

        if not validate_exec(self.name, path_win_str):
            return

        cwd = path_win.parent

        if path_win_str.lower().endswith('.ps1'):  # If PowerShell, run as PowerShell
            powerShellWrapper.exec_powershell(path_win_str)

        elif path_win_str.lower().endswith(('.cmd', '.bat')):  # If CMD, run in new window
            cmdShellWrapper.exec_cmd(path_win_str, wait_for_output=False, in_new_window=True, cwd=cwd)

        elif fully_detached:
            creation_flags = subprocess.CREATE_NEW_PROCESS_GROUP

            if open_console:
                creation_flags |= subprocess.CREATE_NEW_CONSOLE

                subprocess.Popen(
                    [path_win_str],
                    cwd=str(cwd),
                    creationflags=creation_flags,
                    close_fds=True
                )

            else:
                creation_flags |= subprocess.DETACHED_PROCESS

                subprocess.Popen(
                    [path_win_str],
                    cwd=str(cwd),
                    creationflags=creation_flags,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    close_fds=True
                )

        elif open_console:
            subprocess.Popen(
                [path_win_str],
                cwd=str(cwd),
                creationflags=subprocess.CREATE_NEW_CONSOLE,
                close_fds=True
            )

        else:
            print('App Launcher: Executing Regular Launch')
            cmdShellWrapper.exec_cmd(path_win_str, wait_for_output=False, cwd=cwd)

    def __launch_macos(self, fully_detached: bool = False, open_console: bool = False):
        path_macos = Path(self.exec_path)
        path_macos_str = str(path_macos)

        if not validate_exec(self.name, path_macos_str):
            return

        cwd = path_macos.parent
        quoted_path = shlex.quote(path_macos_str)

        if path_macos_str.lower().endswith(('.command', '.sh')):
            ensure_executable(path_macos)
            cmdShellWrapper.exec_cmd(quoted_path, wait_for_output=False, in_new_window=True, cwd=cwd)

        elif open_console:
            cmdShellWrapper.exec_cmd(quoted_path, wait_for_output=False, in_new_window=True, cwd=cwd)

        elif fully_detached:
            ensure_executable(path_macos)
            subprocess.Popen(
                [path_macos_str],
                cwd=str(cwd),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                close_fds=True,
                start_new_session=True,
                env=os.environ.copy()
            )

        else:
            ensure_executable(path_macos)
            cmdShellWrapper.exec_cmd(quoted_path, wait_for_output=False, cwd=cwd)

    def __launch_linux(self, fully_detached: bool = False, open_console: bool = False):
        path_linux = Path(self.exec_path)
        path_linux_str = str(path_linux)

        if not validate_exec(self.name, path_linux_str):
            return

        cwd = path_linux.parent
        quoted_path = shlex.quote(path_linux_str)

        if path_linux_str.lower().endswith('.sh'):
            ensure_executable(path_linux)
            cmdShellWrapper.exec_cmd(quoted_path, wait_for_output=False, in_new_window=True, cwd=cwd)

        elif open_console:
            ensure_executable(path_linux)
            cmdShellWrapper.exec_cmd(quoted_path, wait_for_output=False, in_new_window=True, cwd=cwd)

        elif fully_detached:
            ensure_executable(path_linux)
            subprocess.Popen(
                [path_linux_str],
                cwd=str(cwd),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                close_fds=True,
                start_new_session=True,
                env=os.environ.copy()
            )

        else:
            ensure_executable(path_linux)
            cmdShellWrapper.exec_cmd(quoted_path, wait_for_output=False, cwd=cwd)


class StoreApp(App):
    def __init__(self, name: str, win_app_name: str):
        super().__init__(name)
        self.win_app_name = win_app_name

    def get_application_user_model_id(self) -> Union[str, None]:
        """
        Use this to get the application user model ID of an application from the Windows Store.
        :return: The application's Application User Model ID, if found.
        """
        require_capability(Capability.EXTERNAL_APPLICATIONS, 'get_application_user_model_id')
        exec_cmd = 'Get-StartApps | Where-Object { $_.Name -like "*NAME*" }'.replace('*NAME*', f'*{self.win_app_name}*')

        print(f'Searching for {self.win_app_name}\'s Application User Model ID...')

        ps_output = powerShellWrapper.exec_powershell(exec_cmd)
        print(ps_output)

        for line in ps_output:
            if line.startswith(f'{self.win_app_name} '):
                aumid = line.split(' ')[-1]
                print(f'{self.name}\'s Application User Model ID Found!: {aumid}')
                return aumid

        error_msg = f'Could not recover Application User Model ID for: {self.name}. Install first and try again!'
        log(Severity.ERROR, 'App Launcher', error_msg, popup=True)
        return None

    def launch(self):
        require_capability(Capability.EXTERNAL_APPLICATIONS, 'launch')
        match get_os():
            case OS.WIN:
                aumid = self.get_application_user_model_id()
                if aumid is not None:
                    os.system(f'explorer shell:appsFolder\\{aumid}')

            case OS.MAC:
                log(Severity.ERROR, 'Store App Launcher', 'Windows Apps not supported on macOS', popup=True)

            case OS.LINUX:
                log(Severity.ERROR, 'Store App Launcher', 'Windows Apps not supported on Linux', popup=True)

            case _:
                log(Severity.ERROR, 'Store App Launcher', 'Windows Apps not supported on (Undefined)', popup=True)


class Flatpak(App):
    def __init__(self, name: str, app_id: Union[str, None]):
        super().__init__(name)
        self.app_id = app_id

    def launch(self):
        require_capability(Capability.EXTERNAL_APPLICATIONS, 'launch')
        try:
            subprocess.run(["flatpak", "run", f'{self.app_id}'], check=True)
        except subprocess.CalledProcessError as e:
            print(f"Error launching Flatpak {self.name}: {e}")


def ensure_executable(path: Path) -> None:
    mode = path.stat().st_mode

    if not (mode & stat.S_IXUSR):
        path.chmod(mode | stat.S_IXUSR)


class AppImage(App):
    def __init__(self, name: str, exec_path):
        super().__init__(name)
        self.exec_path = Path(exec_path) if exec_path else None

    def launch(self):
        """
        Launch the AppImage application.
        """
        require_capability(Capability.EXTERNAL_APPLICATIONS, 'launch')
        if not validate_exec(self.name, self.exec_path):
            return

        ensure_executable(self.exec_path)

        # Detach from base process: new session + don't hold stdout/stderr pipes
        p = subprocess.Popen(
            [str(self.exec_path)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=True,
            start_new_session=True,
            cwd=str(self.exec_path.parent),
            env=os.environ.copy(),
        )

        return p.pid


def validate_exec(name, exec_path):
    if exec_path is None or exec_path == 'None':
        msg = f'{name} path is not specified (None) for current Operating System! Update code and try again!'
        log(Severity.ERROR, 'App Launcher', msg, popup=True)
        return False

    elif not os.path.isfile(exec_path):
        msg = (f'{name} is not currently installed (Expected location: {exec_path}). '
            f'Install first and try again!')
        log(Severity.ERROR, 'App Launcher', msg, popup=True)
        return False

    return True


def set_app_executable_permissions(app_path: Path):
    """
    For macOS, gets the run permissions for a given .app by entering chmod +x in the terminal.
    """

    # Get Contents/MacOS path
    contents_macos_dir = dirUtils.Directory(Path(app_path, 'Contents', 'MacOS'))

    if not os.path.isdir(contents_macos_dir.path):
        print('Can\'t get app run permissions, no Contents/MacOS sub folder!')
        return

    # Figure out the exec list
    exec_file_lst: List[fileUtils.File] = contents_macos_dir.list_files()

    # For each exec file, apply permissions
    for exec_file in exec_file_lst:
        exec_file.set_executable_permission()


def open_uri(uri: str):
    """
    Open a URI using the operating system's registered protocol handler.
    """
    require_capability(Capability.EXTERNAL_APPLICATIONS, 'open_uri')

    match get_os():
        case OS.WIN:
            os.startfile(uri)

        case OS.MAC:
            subprocess.Popen(
                ['open', uri],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL
            )

        case OS.LINUX:
            subprocess.Popen(
                ['xdg-open', uri],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True
            )

        case _:
            log(Severity.ERROR, 'App Launcher', f'Unable to open URI on unsupported operating system: "{uri}"')


def _quiet_command_succeeds(command: list[str]) -> bool:
    try:
        result = subprocess.run(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    except OSError:
        return False
    return result.returncode == 0


def is_process_running(name: str, command_line_markers: Iterable[str] = ()) -> bool:
    """
    Return whether a process whose executable is called ``name`` is running.

    Windows asks ``tasklist`` for ``<name>.exe``; macOS uses an exact ``pgrep -x``. Linux compares
    ``/proc/<pid>/comm`` case-insensitively and also matches any process whose command line contains one of
    ``command_line_markers`` (for example a Flatpak application ID), falling back to ``pgrep -ix`` without ``/proc``.
    Probe failures report ``False``.
    """
    match get_os():
        case OS.WIN:
            image = f'{name}.exe'
            try:
                result = subprocess.run(['tasklist', '/FI', f'IMAGENAME eq {image}', '/FO', 'CSV', '/NH'],
                                        capture_output=True, text=True, check=False)
            except OSError:
                return False
            return image.lower() in result.stdout.lower()
        case OS.MAC:
            return _quiet_command_succeeds(['pgrep', '-x', name])
        case OS.LINUX:
            return _linux_process_running(name.lower(), tuple(marker.lower() for marker in command_line_markers))
        case _:
            return False


def _linux_process_running(name: str, markers: tuple[str, ...]) -> bool:
    proc_path = Path('/proc')
    if not proc_path.is_dir():
        return _quiet_command_succeeds(['pgrep', '-i', '-x', name])
    for process_path in proc_path.iterdir():
        if not process_path.name.isdigit():
            continue
        try:
            if (process_path / 'comm').read_text(encoding='utf-8', errors='ignore').strip().lower() == name:
                return True
            if markers:
                command_line = (process_path / 'cmdline').read_bytes().replace(b'\x00', b' ').decode(
                    'utf-8', errors='ignore').lower()
                if any(marker in command_line for marker in markers):
                    return True
        except OSError:
            continue
    return False
