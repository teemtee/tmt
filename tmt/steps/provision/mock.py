import fcntl
import functools
import io
import os
import select
import shlex
import subprocess
from collections.abc import Generator
from types import TracebackType
from typing import Any, Callable, Optional, Self, Union, cast

import tmt
import tmt.guest
import tmt.log
import tmt.package_managers
import tmt.steps
import tmt.steps.provision
import tmt.utils
from tmt.container import container, field
from tmt.guest import RebootMode
from tmt.utils import Command, OnProcessEndCallback, OnProcessStartCallback, Path, ShellScript
from tmt.utils.environment import Environment
from tmt.utils.feeling_safe import UB_PROVISION_MOCK_PLUGIN
from tmt.utils.wait import Waiting

MOCK_PIPE: Path = Path('/srv/tmt-mock')
MOCK_PIPE_STDOUT: Path = MOCK_PIPE / 'stdout'
MOCK_PIPE_STDERR: Path = MOCK_PIPE / 'stderr'
MOCK_PIPE_RETURNCODE: Path = MOCK_PIPE / 'returncode'
MOCK_PIPE_FILESYNC: Path = MOCK_PIPE / 'filesync'


@functools.cache
def mock_config(root: Optional[str], logger: tmt.log.Logger) -> dict[str, Any]:
    try:
        import mockbuild.config

    except ImportError as error:
        from tmt.utils.hints import print_hints

        print_hints('provision/mock', logger=logger)
        raise tmt.utils.ProvisionError('Could not import mockbuild.config module.') from error

    return cast(dict[str, Any], mockbuild.config.simple_load_config(root or 'default'))


@container
class MockGuestData(tmt.guest.GuestData):
    root: Optional[str] = field(
        default=None,
        option=('-r', '--root'),
        metavar='ROOT',
        help="""
             Mock chroot configuration file.
             The ``--root`` flag to be passed to the mock process.
             """,
    )
    rootdir: Optional[Path] = field(
        default=None,
        option=('--rootdir'),
        metavar='ROOTDIR',
        help='The path for where the chroot should be built.',
        normalize=tmt.utils.normalize_path,
    )

    def to_spec(self) -> tmt.steps._RawStepData:
        return cast(
            tmt.steps._RawStepData,
            {
                **super().to_spec(),
                'rootdir': str(self.rootdir) if self.rootdir else None,
            },
        )

    def to_minimal_spec(self) -> tmt.steps._RawStepData:
        spec = {**super().to_minimal_spec()}
        spec.pop('rootdir', None)
        if self.rootdir:
            spec['rootdir'] = str(self.rootdir)
        return cast(tmt.steps._RawStepData, spec)


@container
class ProvisionMockData(MockGuestData, tmt.steps.provision.ProvisionStepData):
    pass


class _ManagedEpollIo(io.FileIO):
    """
    Context manager for file descriptors registered with epoll.
    Wraps a ``select.epoll`` object and a file descriptor, itself wrapped as an
    ``FileIO`` object.
    In addition to context manager operations done by ``FileIO``, invokes
    ``register`` upon ``__enter__`` and ``unregister`` upon ``__exit__``.
    The object keeps track of whether it is registered.

    See: https://docs.python.org/3/library/select.html#edge-and-level-trigger-polling-epoll-objects
    """

    epoll: 'select.epoll'
    registered: bool

    def __init__(self, *args: Any, epoll: 'select.epoll', **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.epoll = epoll
        self.registered = False

    def __enter__(self) -> Self:
        super().__enter__()
        self.epoll.register(super().fileno(), select.EPOLLIN)
        self.registered = True
        return self

    def try_unregister(self) -> None:
        if self.registered:
            self.epoll.unregister(super().fileno())
            self.registered = False

    def __exit__(
        self,
        exc_type: Optional[type[BaseException]],
        exc_value: Optional[BaseException],
        exc_traceback: Optional[TracebackType],
    ) -> None:
        self.try_unregister()
        super().__exit__(exc_type, exc_value, exc_traceback)


class _DecodingStream:
    """
    Lazy object that collects chunks of bytes and decodes them when a newline is encountered.
    Data is added with the `+=` operator.
    """

    #: Function receiving the decoded text line-by-line as soon as it is available.
    #: Whenever data is added to this object using the `+=` operator, if a new line
    #: was encountered, the line is decoded and passed to this function.
    log_func: Callable[[str], None]
    #: The content of the byte buffer accumulated by adding content to this object.
    output: bytes
    #: The decoded ``output``.
    string: str

    def __init__(self, log_func: Callable[[str], None]):
        self.log_func = log_func
        self.output = b''
        self.string = ''

    def __iadd__(self, content: bytes) -> Self:
        self.output += content
        while True:
            pos = self.output.find(b'\n')
            if pos == -1:
                break
            string = self.output[:pos].decode('utf-8', errors='replace')
            self.output = self.output[pos + 1 :]
            self.log_func(string)
            self.string += string
            self.string += '\n'
        return self


class MockShell:
    def __init__(self, parent: 'GuestMock') -> None:
        self.parent = parent
        self.mock_shell: Optional[subprocess.Popen[str]] = None

        # `select.epoll` is not available on non-Linux platforms.
        # The `ruff` linter complains but for no good reason, so we silence it.
        self.epoll: Optional['select.epoll'] = None  # noqa: UP037

    def __del__(self) -> None:
        self.exit_shell()

    def exit_shell(self) -> None:
        if self.mock_shell is not None:
            self.parent.debug('mock', 'Exiting shell...', color='blue', level=2)
            if self.epoll is not None:
                self.epoll.close()
                self.epoll = None
            self.mock_shell.communicate()
            self.mock_shell = None
            self.parent.debug('mock', 'Exited shell.', color='blue', level=2)

    def _simple_execute(self, *commands: str) -> None:
        """
        Invoke commands in the mock shell without checking for errors.
        This is done by writing the commands to the shell, ending each with
        a newline.
        """

        assert self.epoll is not None
        assert self.mock_shell is not None
        assert self.mock_shell.stdin is not None
        assert self.mock_shell.stdout is not None
        assert self.mock_shell.stderr is not None
        finished_keyword = 'TMT_FINISHED_EXEC'

        self.mock_shell.stdin.write('\n'.join(commands))
        # Issue a command writing a terminator on the standard output after all
        # the previous commands are finished.
        self.mock_shell.stdin.write(f'\necho {finished_keyword}\n')
        self.mock_shell.stdin.flush()

        # Wait until we read the `finished_keyword`.
        while True:
            mock_shell_result = self.mock_shell.poll()
            if mock_shell_result is not None:
                raise tmt.utils.ProvisionError(f'Mock shell abruptly exited: {mock_shell_result}.')
            events = self.epoll.poll()
            for fileno, _ in events:
                if fileno == self.mock_shell_stdout_fd and self.mock_shell.stdout.read().endswith(
                    f'{finished_keyword}\n'
                ):
                    break
            else:
                continue
            break
        for line in self.mock_shell.stderr.readlines():
            self.parent.debug('mock', line.rstrip(), color='blue', level=3)

    def enter_shell(self) -> None:
        command = self.parent.mock_command_prefix.to_popen()
        command.append('-q')

        # TODO should networking be configurable?
        command.append('--enable-network')

        # Bind-mounting can be an easy way to implement push/pull.
        # Currently we do not use it.
        """
        command.append('--enable-plugin=bind_mount')
        command.append(
            '--plugin-option=bind_mount:dirs=['
            f'("{shlex.quote(str(self.parent.run_workdir))}", '
            f'"{shlex.quote(str(self.parent.run_workdir))}")'
            ']'
        )
        """

        command.append('--shell')

        self.parent.debug('mock', 'Entering shell.', color='blue', level=2)
        self.parent.debug('mock', f'Command line arguments: {command}.', color='blue', level=3)
        self.mock_shell = subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        self.epoll = select.epoll()

        assert self.mock_shell.stdout is not None
        assert self.mock_shell.stderr is not None
        assert self.mock_shell.stdin is not None
        assert self.epoll is not None

        self.mock_shell_stdout_fd = self.mock_shell.stdout.fileno()
        flags = fcntl.fcntl(self.mock_shell_stdout_fd, fcntl.F_GETFL)
        fcntl.fcntl(self.mock_shell_stdout_fd, fcntl.F_SETFL, flags | os.O_NONBLOCK)
        self.epoll.register(self.mock_shell_stdout_fd, select.EPOLLIN)

        self.mock_shell_stderr_fd = self.mock_shell.stderr.fileno()
        flags = fcntl.fcntl(self.mock_shell_stderr_fd, fcntl.F_GETFL)
        fcntl.fcntl(self.mock_shell_stderr_fd, fcntl.F_SETFL, flags | os.O_NONBLOCK)
        self.epoll.register(self.mock_shell_stderr_fd, select.EPOLLIN)

        # We need to wait until mock shell is ready. That is when it prints the
        # prompt on its stdout.
        # Meanwhile we want to log all the content from stderr.
        #
        # Failure to launch mock shell is detected by two ways: either .poll()
        # returns a the exit code number or mock shell outputs an empty string
        # to its stdout, while the process is not yet finished.
        mock_shell_result = None
        while True:
            mock_shell_result = self.mock_shell.poll()
            if mock_shell_result is not None:
                break
            events = self.epoll.poll()
            if len(events) == 1 and events[0][0] == self.mock_shell_stdout_fd:
                if not self.mock_shell.stdout.read():
                    mock_shell_result = self.mock_shell.wait()
                # shell is ready
                break
            for fileno, _ in events:
                if fileno == self.mock_shell_stderr_fd:
                    for line in self.mock_shell.stderr.readlines():
                        self.parent._logger.debug('stderr', line.rstrip(), color='yellow', level=3)

        if mock_shell_result is not None:
            raise tmt.utils.ProvisionError(
                f'Failed to launch mock shell: exited {mock_shell_result}.'
            )

        mkfifo_cmd = 'mkfifo'
        for path in (MOCK_PIPE_STDOUT, MOCK_PIPE_STDERR, MOCK_PIPE_RETURNCODE, MOCK_PIPE_FILESYNC):
            mkfifo_cmd += f' {path}'

        # Prepare the tmt-mock communication pipes inside the chroot.
        self._simple_execute(
            f'rm -rf {MOCK_PIPE}',
            f'mkdir {MOCK_PIPE}',
            mkfifo_cmd,
            f'chmod -R a+rw {MOCK_PIPE}',
        )

        self.parent.debug('mock', 'Shell is ready.', color='blue', level=2)

    def _managed_epoll_io(self, path: Path) -> _ManagedEpollIo:
        assert self.epoll is not None
        io_flags: int = os.O_RDONLY | os.O_NONBLOCK
        return _ManagedEpollIo(
            os.open(str(self.parent.root_path / path.unrooted()), io_flags), epoll=self.epoll
        )

    def _spawn_command(
        self,
        command: Command,
        *,
        cwd: Optional[Path] = None,
        environment: Optional[Environment] = None,
        friendly_command: Optional[str] = None,
        log: Optional[tmt.log.VerboseLoggingFunction] = None,
        silent: bool = False,
        logger: tmt.log.Logger,
        join: Optional[bool] = None,
        timeout: Optional[int] = None,
        **kwargs: Any,
    ) -> Generator[tuple[str, str]]:
        """
        Spawn a command in the shell. The first call to ``next`` will start
        executing it (returns nothing). The second call to ``next`` will finish
        the command returning its standard outputs.
        """

        if self.mock_shell is None:
            self.enter_shell()

        if kwargs is not None and len(kwargs) != 0:
            logger.debug(
                'mock',
                f'execute: unrecognized keyword arguments: {", ".join(kwargs.keys())}.',
                color='blue',
                level=2,
            )

        # The friendly command version would be emitted only when we were not
        # asked to be quiet.
        if not silent and friendly_command:
            (log or logger.info)('cmd', friendly_command, color='yellow', level=2)

        # Fail nicely if the working directory does not exist.
        if cwd:
            chroot_cwd = self.parent.root_path / (
                cwd.relative_to('/') if cwd.is_absolute() else cwd
            )
            if not chroot_cwd.exists():
                raise tmt.utils.GeneralError(
                    f"The working directory '{chroot_cwd}' does not exist."
                )

        shell_command_components: list[str] = [str(command)]

        if environment is not None:
            shell_command_components = [
                *environment.to_shell(),
                *shell_command_components,
            ]

        if cwd is not None:
            shell_command_components = [
                '(',
                f'cd {shlex.quote(str(cwd))}',
                '&&',
                *shell_command_components,
                ')',
            ]

        shell_command_components = [
            *shell_command_components,
            f'1>{MOCK_PIPE_STDOUT}',
            f'2>{MOCK_PIPE_STDERR}' if not join else '2>&1',
            ';',
            f'echo $?>{MOCK_PIPE_RETURNCODE}',
        ]

        shell_command = ' '.join(shell_command_components) + '\n'

        logger.debug(
            'mock', f'Executing shell command: {shell_command[:-1]}', color='blue', level=2
        )

        with (
            self._managed_epoll_io(MOCK_PIPE_STDOUT) as stdout_io,
            self._managed_epoll_io(MOCK_PIPE_STDERR) as stderr_io,
            self._managed_epoll_io(MOCK_PIPE_RETURNCODE) as returncode_io,
        ):
            stdout_fd = stdout_io.fileno()
            stderr_fd = stderr_io.fileno()
            returncode_fd = returncode_io.fileno()

            assert self.epoll is not None
            assert self.mock_shell is not None
            assert self.mock_shell.stdin is not None
            assert self.mock_shell.stdout is not None
            assert self.mock_shell.stderr is not None

            self.mock_shell.stdin.write(shell_command)
            self.mock_shell.stdin.flush()

            # For command output logging, use either the given logging callback, or
            # use the given logger & emit to verbose log.
            # NOTE Command.run uses debug, not verbose.
            output_logger: tmt.log.VerboseLoggingFunction = (
                (log or logger.info) if not silent else logger.info
            )

            stream_out = _DecodingStream(
                lambda text: output_logger('stdout', text, color='yellow', level=3)
            )
            stream_err = _DecodingStream(
                lambda text: output_logger('stderr', text, color='yellow', level=3)
            )
            returncode = None

            yield  # type: ignore[misc]

            while self.mock_shell.poll() is None:
                # The `epoll.poll` call returns a list of pairs of all the
                # events, that are currently ready. The pair consists of the
                # file descriptor and the event type (we only registered
                # select.EPOLLIN - ready for reading).
                #
                # `epoll.poll` is level-based: each time it is invoked, it
                # returns a list of descriptors which are ready and it will
                # contain those descriptors until we actually read from the
                # descriptor.
                events = self.epoll.poll(timeout=timeout)

                if len(events) == 0:
                    # TODO
                    # kill the process spawned inside the mock shell
                    pass

                # The command is finished when the returncode is written to its
                # file.
                # We want to break loop after we handled all the epoll events
                # other than `returncode` because the event ordering is not
                # guaranteed.
                if len(events) == 1 and events[0][0] == returncode_fd:
                    try:
                        # Read the return code number string into a large enough buffer.
                        content = os.read(returncode_fd, 16)
                    except BlockingIOError:
                        # EAGAIN: the writer opened the FIFO but has not written data yet.
                        # Keep waiting.
                        continue
                    if not content:
                        # EPOLLHUP with no data: the writer (echo $?>) has not
                        # yet opened the FIFO. Keep waiting until it does.
                        continue
                    try:
                        returncode = int(content.decode('ascii').strip())
                    except ValueError:
                        # Missing `returncode` is handled outside of the loop.
                        break
                    finally:
                        returncode_io.try_unregister()
                    break
                for fileno, _ in events:
                    if fileno == self.mock_shell_stdout_fd:
                        # Mock prints newlines on stdout.
                        self.mock_shell.stdout.read()
                    elif fileno == self.mock_shell_stderr_fd:
                        # Whatever we sent on mock shell's input it prints on
                        # the stderr so just discard it.
                        self.mock_shell.stderr.read()
                    elif fileno == stdout_fd:
                        content = os.read(stdout_fd, 128)
                        stream_out += content
                        if not content:
                            stdout_io.try_unregister()
                    elif fileno == stderr_fd:
                        content = os.read(stderr_fd, 128)
                        stream_err += content
                        if not content:
                            stderr_io.try_unregister()

            stdout = stream_out.string
            stderr = stream_err.string

            if returncode is None:
                raise tmt.utils.RunError(
                    'Invalid state when executing command '
                    f"'{friendly_command or shell_command}'.",
                    command,
                    127,
                    stdout=stdout,
                    stderr=stderr,
                )
            if returncode != 0:
                raise tmt.utils.RunError(
                    f"Command '{friendly_command or shell_command}' returned {returncode}.",
                    command,
                    returncode,
                    stdout=stdout,
                    stderr=stderr,
                )
            yield (stdout, stderr)

    def execute(self, *args: Any, **kwargs: Any) -> tuple[str, str]:
        process = self._spawn_command(*args, **kwargs)
        next(process)
        return next(process)


class GuestMock(tmt.Guest):
    """
    Mock environment
    """

    _data_class = MockGuestData
    root: Optional[str] = None
    rootdir: Optional[Path] = None

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)

        self.mock_command_prefix = Command('mock')
        if self.root is not None:
            self.mock_command_prefix += Command('-r', self.root)
        if self.rootdir is not None:
            self.mock_command_prefix += Command('--rootdir', str(self.rootdir))
        root_path = (
            (self.mock_command_prefix + Command('--print-root-path'))
            .run(cwd=None, logger=self._logger)
            .stdout
        )
        assert root_path is not None
        self.root_path = Path(root_path.rstrip())

        self.mock_shell = MockShell(parent=self)

    @property
    def is_ready(self) -> bool:
        """
        Mock is always ready
        """
        return True

    def _run_ansible(
        self,
        playbook: tmt.guest.AnsibleApplicable,
        playbook_root: Optional[Path] = None,
        extra_args: Optional[str] = None,
        friendly_command: Optional[str] = None,
        log: Optional[tmt.log.VerboseLoggingFunction] = None,
        silent: bool = False,
    ) -> tmt.utils.CommandOutput:
        """
        Run an Ansible playbook on the guest.

        This is a main workhorse for :py:meth:`ansible`. It shall run the
        playbook in whatever way is fitting for the guest and infrastructure.

        :param playbook: path to the playbook to run.
        :param playbook_root: if set, ``playbook`` path must be located
            under the given root path.
        :param extra_args: additional arguments to be passed to ``ansible-playbook``
            via ``--extra-args``.
        :param friendly_command: if set, it would be logged instead of the
            command itself, to improve visibility of the command in logging output.
        :param log: a logging function to use for logging of command output. By
            default, ``logger.debug`` is used.
        :param silent: if set, logging of steps taken by this function would be
            reduced.
        """

        raise NotImplementedError("Ansible is not currently supported.")

    def execute(
        self,
        command: Union[Command, ShellScript],
        cwd: Optional[Path] = None,
        environment: Optional[Environment] = None,
        friendly_command: Optional[str] = None,
        test_session: bool = False,
        immediately: bool = True,
        tty: bool = False,
        silent: bool = False,
        log: Optional[tmt.log.VerboseLoggingFunction] = None,
        interactive: bool = False,
        on_process_start: Optional[OnProcessStartCallback] = None,
        on_process_end: Optional[OnProcessEndCallback] = None,
        sourced_files: Optional[list[Path]] = None,
        **kwargs: Any,
    ) -> tmt.utils.CommandOutput:
        """
        Execute the command in a running mock shell for increased speed.
        """

        if self.is_dry_run:
            return tmt.utils.CommandOutput(stdout=None, stderr=None)

        sourced_files = sourced_files or []

        if self.mock_shell.mock_shell is None:
            self.mock_shell.enter_shell()

        for file in reversed(sourced_files):
            if isinstance(command, Command):
                command = (
                    ShellScript(f'source {shlex.quote(str(file))}').to_shell_command()
                    + Command("&&")
                    + command
                )
            else:
                command = ShellScript(f'source {shlex.quote(str(file))}') + command

        actual_command = command if isinstance(command, Command) else command.to_shell_command()
        if on_process_start:
            assert self.mock_shell.mock_shell is not None  # narrow type

            # ignore[arg-type]: `on_process_start` expects `Popen[bytes]`,
            # `mock_shell` is `Popen[str]`. Callbacks are not supposed to
            # communicate with the process, but it's not written down anywhere.
            # Tracked in https://github.com/teemtee/tmt/issues/4097
            on_process_start(
                actual_command,
                self.mock_shell.mock_shell,  # type: ignore[arg-type]
                self._logger,
            )
        command_output = tmt.utils.CommandOutput(
            *self.mock_shell.execute(
                actual_command,
                cwd=cwd,
                environment=environment,
                friendly_command=friendly_command or str(command),
                logger=self._logger,
                **kwargs,
            )
        )
        if on_process_end is not None:
            try:
                on_process_end(
                    actual_command,
                    self.mock_shell.mock_shell,  # type: ignore[arg-type]
                    command_output,
                    self._logger,
                )

            except Exception as exc:
                tmt.utils.show_exception_as_warning(
                    exception=exc,
                    message=f'On-process-end callback {on_process_end.__name__} failed.',
                    logger=self._logger,
                )
        return command_output

    def reboot(
        self,
        mode: RebootMode = RebootMode.SOFT,
        command: Optional[Union[Command, ShellScript]] = None,
        waiting: Optional[Waiting] = None,
    ) -> bool:
        # TODO refresh shell, or is that for `reconnect`?
        self.debug(f"Doing nothing to reboot guest '{self.primary_address}'.", level=2)
        return False

    def remove(self) -> None:
        """
        Currently do not prune the mock chroot, that may be undesirable.
        """
        # TODO consider whether we really want this
        pass

    def _do_scrub(self) -> None:
        """
        This is the actual implementation of `remove`.
        """
        (self.mock_command_prefix + Command('--scrub=all')).run(cwd=None, logger=self._logger)

    def suspend(self) -> None:
        self.stop(logger=self._logger)

    def start(self) -> None:
        if self.is_dry_run:
            return

        self.mock_shell.enter_shell()

    def stop(self, logger: tmt.log.Logger) -> None:
        self.mock_shell.exit_shell()
        self.run(Command('rm', '-rf', str(self.root_path / MOCK_PIPE)))

    def push(
        self,
        source: Optional[Path] = None,
        destination: Optional[Path] = None,
        options: Optional[tmt.guest.TransferOptions] = None,
        superuser: bool = False,
    ) -> None:
        """
        Push content into the mock chroot via a pipe at `MOCK_PIPE_FILESYNC`.
        For directories we use tar.
        For files we use `cp` or `install`.
        Compress option is ignored, it only slows down the execution.
        Create destination option is ignored, there were problems with workdir.
        """
        if self.is_dry_run:
            return

        # TODO chmod permissions for tar
        options = options or tmt.guest.DEFAULT_PUSH_OPTIONS
        excludes = Command()
        permissions = Command()
        if options.chmod is not None:
            permissions = Command('-m', f'{options.chmod:03o}')
        for exclude in options.exclude:
            excludes += Command(f'--exclude={exclude}')
        source = source or self.plan_workdir
        destination = destination or source

        if options.delete:
            self.mock_shell.execute(Command('rm', '-rf', str(destination)), logger=self._logger)
        if source.is_dir():
            self.mock_shell.execute(Command('mkdir', '-p', str(destination)), logger=self._logger)
            p = self.mock_shell._spawn_command(
                Command('tar', '-C', str(destination), '-xf', str(MOCK_PIPE_FILESYNC)) + excludes,
                logger=self._logger,
            )
            next(p)
            (
                Command(
                    'tar',
                    '-C',
                    str(source),
                    '-cf',
                    str(self.root_path / MOCK_PIPE_FILESYNC.unrooted()),
                    '.',
                )
            ).run(cwd=None, logger=self._logger)
            next(p)
        else:
            self.mock_shell.execute(
                Command('mkdir', '-p', str(destination.parent)), logger=self._logger
            )
            p = self.mock_shell._spawn_command(
                Command('install', str(MOCK_PIPE_FILESYNC), str(destination)) + permissions,
                logger=self._logger,
            )
            next(p)
            Command('cp', str(source), str(self.root_path / MOCK_PIPE_FILESYNC.unrooted())).run(
                cwd=None, logger=self._logger
            )
            next(p)

    def pull(
        self,
        source: Optional[Path] = None,
        destination: Optional[Path] = None,
        options: Optional[tmt.guest.TransferOptions] = None,
    ) -> None:
        """
        Pull content from the mock chroot via a pipe at `MOCK_PIPE_FILESYNC`.
        For directories we use tar.
        For files we use `cp` or `install`.
        Compress option is ignored, it only slows down the execution.
        """
        if self.is_dry_run:
            return

        # TODO chmod permissions for tar
        options = options or tmt.guest.DEFAULT_PULL_OPTIONS
        excludes = Command()
        permissions = Command()
        if options.chmod is not None:
            permissions = Command('-m', f'{options.chmod:03o}')
        for exclude in options.exclude:
            excludes += Command(f'--exclude={exclude}')
        source = source or self.plan_workdir
        destination = destination or source
        source_in_chroot = self.root_path / source.relative_to('/')

        if not source_in_chroot.exists():
            if options.create_destination:
                Command('mkdir', '-p', str(destination)).run(cwd=None, logger=self._logger)
        elif source_in_chroot.is_dir():
            if options.create_destination:
                Command('mkdir', '-p', str(destination)).run(cwd=None, logger=self._logger)
            p = self.mock_shell._spawn_command(
                Command('tar', '-C', str(source), '-cf', str(MOCK_PIPE_FILESYNC), '.'),
                logger=self._logger,
            )
            next(p)
            (
                Command(
                    'tar',
                    '-C',
                    str(destination),
                    '-xf',
                    str(self.root_path / MOCK_PIPE_FILESYNC.unrooted()),
                )
                + excludes
            ).run(cwd=None, logger=self._logger)
            next(p)
        else:
            if options.create_destination:
                Command('mkdir', '-p', str(destination.parent)).run(cwd=None, logger=self._logger)
            p = self.mock_shell._spawn_command(
                Command('cp', str(source), str(MOCK_PIPE_FILESYNC)), logger=self._logger
            )
            next(p)
            (
                Command(
                    'install',
                    str(self.root_path / MOCK_PIPE_FILESYNC.unrooted()),
                    str(destination),
                )
                + permissions
            ).run(cwd=None, logger=self._logger)
            next(p)


@tmt.steps.provides_method(
    'mock',
    installation_hint="""
        Make sure ``mock`` package is installed.
    """,
)
class ProvisionMock(tmt.steps.provision.ProvisionPlugin[ProvisionMockData]):
    """
    Use the mock tool for the test execution.

    Tests will be executed inside a mock buildroot.

    .. warning::

        While the plugin is roughly as safe as ``container`` provisioning,
        it has access to local filesystem. As an unsafe behavior, this
        plugin must be explicitly allowed and requires either
        ``--allow-unsafe-behavior=provision/mock`` or ``--feeling-safe``.

    Using the plugin:

    .. code-block:: yaml

        provision:
            how: mock
            root: fedora-rawhide-x86_64

    .. code-block:: shell

        provision --how mock --root fedora-rawhide-x86_64

    .. note::

        Neither hard nor soft reboot is supported.
    """

    _data_class = ProvisionMockData
    _guest_class = GuestMock

    _thread_safe = True

    # Guest instance
    _guest = None

    def go(self, *, logger: Optional[tmt.log.Logger] = None) -> None:
        """
        Provision the container
        """

        super().go(logger=logger)

        # Create a GuestMock instance
        data = MockGuestData.from_plugin(self)

        # NOTE this may be unnecessary, tmt package manager detection should work fine
        # but mock already knows what the package manager is...
        # If this provisioning is selected, then we force the use of `mock-` package manager.
        # NOTE use a global variable instead?
        tmt.package_managers.find_package_manager(
            f"mock-{mock_config(data.root, logger=self._logger)['package_manager']}"
        ).probe_command = tmt.utils.Command('/usr/bin/true')

        # NOTE any better ideas?
        data.primary_address = (str(data.root) if data.root is not None else '<default>') + (
            f'@{data.rootdir}' if data.rootdir is not None else ''
        )

        data.show(verbose=self.verbosity_level, logger=self._logger)

        UB_PROVISION_MOCK_PLUGIN.assert_is_allowed(self._logger)

        if data.hardware and data.hardware.constraint:
            self.warn("The 'mock' provision plugin does not support hardware requirements.")

        self._guest = self._guest_class(
            logger=self._logger,
            data=data,
            name=self.name,
            parent=self.step,
        )
        self._guest.start()
        self._guest.setup()
