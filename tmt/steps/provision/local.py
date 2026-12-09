import functools
import shlex
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any, Optional, Union, cast

import tmt
import tmt.guest
import tmt.log
import tmt.steps
import tmt.steps.provision
import tmt.steps.scripts
import tmt.utils
from tmt.container import container
from tmt.guest import RebootMode, TransferOptions
from tmt.steps import Step
from tmt.utils import (
    Command,
    OnProcessEndCallback,
    OnProcessStartCallback,
    Path,
    ShellScript,
)
from tmt.utils.environment import Environment
from tmt.utils.feeling_safe import UB_PROVISION_LOCAL_PLUGIN
from tmt.utils.hints import get_hint
from tmt.utils.wait import Waiting

if TYPE_CHECKING:
    from tmt.steps.provision import Provision


@container
class ProvisionLocalData(tmt.guest.GuestData, tmt.steps.provision.ProvisionStepData):
    pass


class GuestLocal(tmt.Guest):
    """
    Local Host
    """

    localhost = True
    parent: Optional[tmt.steps.Step]

    @property
    def scripts_path(self) -> Path:
        """
        Absolute path to tmt scripts directory
        """

        # TODO: For now we ignore the 'TMT_SCRIPTS_DIR' variable.
        # To be fixed in https://github.com/teemtee/tmt/issues/4081
        assert isinstance(self.parent, Step)
        return self.parent.run_workdir.absolute() / tmt.steps.scripts.SCRIPTS_DIR_NAME

    @property
    def is_ready(self) -> bool:
        """
        Local is always ready
        """

        return True

    # TODO: the existence of this method is very questionable, it may
    # go away while works on https://github.com/teemtee/tmt/pull/4364
    # continue.
    def _prepare_command_environment(
        self, environment: Optional[Environment] = None
    ) -> Environment:
        # `local` plugin exposes the tmt environment to commands that
        # do not provide their own environment, but it is not expected
        # to expose this environment to user-provided code: tests,
        # `prepare` scripts, etc.
        if environment is None:
            environment = Environment.from_environ()

            environment.update(
                Environment.build_environment(
                    plan=self.parent.plan if self.parent else None,
                    run=self.parent.plan.my_run if self.parent else None,
                    guest=self,
                    logger=self._logger,
                )
            )

            return environment

        return super()._prepare_command_environment(environment=environment)

    @functools.cached_property
    def ansible_host_vars(self) -> dict[str, Any]:
        return {
            **super().ansible_host_vars,
            'ansible_host': 'localhost',
            'ansible_connection': 'local',
        }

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

        playbook = self._sanitize_ansible_playbook_path(playbook, playbook_root)

        inventory_path = cast('Provision', self.parent).plan.provision.ansible_inventory_path
        self.debug(f"Using Ansible inventory file '{inventory_path}'", level=2)

        try:
            return self._run_guest_command(
                Command(
                    'sudo',
                    '-E',
                    'ansible-playbook',
                    *self._ansible_verbosity(),
                    *self._ansible_extra_args(extra_args),
                    '-i',
                    inventory_path,
                    '--limit',
                    self.name,
                    playbook,
                ),
                environment=self._prepare_ansible_command_environment(),
                friendly_command=friendly_command,
                log=log,
                silent=silent,
            )
        except tmt.utils.RunError as exc:
            hint = get_hint('ansible-not-available', ignore_missing=False)

            if hint.search_cli_patterns(exc.stderr, exc.stdout, exc.message):
                hint.print(self._logger)

            raise exc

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
        Execute command on localhost
        """

        sourced_files = sourced_files or []

        if tty:
            self.warn("Ignoring requested tty, not supported by the 'local' provision plugin.")

        # Accumulate all necessary commands - they will form a "shell" script, a single
        # string passed to a shell executed on the local host.
        script = ShellScript.from_scripts(
            self._prepare_command_environment(environment=environment).to_shell_exports()
        )

        for file in reversed(sourced_files or []):
            script += ShellScript(f'source {shlex.quote(str(file))}')

        if isinstance(command, Command):
            script += command.to_script()

        else:
            script += command

        # Run the command under the prepared environment
        return self._run_guest_command(
            script.to_shell_command(),
            log=log,
            friendly_command=friendly_command or str(command),
            silent=silent,
            cwd=cwd,
            # Do not add tmt environment by default: if necessary, it has been
            # already baked into the `script` in `_prepare_command_environment`.
            environment=Environment(),
            interactive=interactive,
            on_process_start=on_process_start,
            on_process_end=on_process_end,
            **kwargs,
        )

    def install_scripts(self, scripts: Sequence[tmt.steps.scripts.Script]) -> None:
        self.debug("No installation of tmt scripts is needed on localhost.", level=2)

    def start(self) -> None:
        """
        Start the guest
        """

        self.debug(f"Doing nothing to start guest '{self.primary_address}'.", level=2)

        self.info('primary address', self.primary_address, color='green', level=2)
        self.info('topology address', self.topology_address, color='green', level=2)

        self.assert_reachable()

    def stop(self, logger: tmt.log.Logger) -> None:
        """
        Stop the guest
        """

        logger.debug(f"Doing nothing to stop guest '{self.primary_address}'.", level=2)

    def reboot(
        self,
        mode: RebootMode = RebootMode.SOFT,
        command: Optional[Union[Command, ShellScript]] = None,
        waiting: Optional[Waiting] = None,
    ) -> bool:
        # No localhost reboot allowed!
        self.debug(f"Doing nothing to reboot guest '{self.primary_address}'.", level=2)

        return False

    def push(
        self,
        source: Optional[Path] = None,
        destination: Optional[Path] = None,
        options: Optional[TransferOptions] = None,
        superuser: bool = False,
    ) -> None:
        """
        Nothing to be done to push workdir
        """

    def pull(
        self,
        source: Optional[Path] = None,
        destination: Optional[Path] = None,
        options: Optional[TransferOptions] = None,
    ) -> None:
        """
        Nothing to be done to pull workdir
        """


@tmt.steps.provides_method('local')
class ProvisionLocal(tmt.steps.provision.ProvisionPlugin[ProvisionLocalData]):
    #
    # This plugin docstring has been reviewed and updated to follow
    # our documentation best practices. When changing it, please make
    # sure new changes are following them as well.
    #
    # https://tmt.readthedocs.io/en/stable/contribute.html#docs
    #
    """
    Use the localhost for the test execution.

    Do not provision any system, tests will be executed directly on the
    localhost.

    .. warning::

        In general, it is not recommended to run tests on your local
        machine as there might be security risks. Run only those tests
        which you know are safe so that you don't destroy your
        workstation ;-)

        As an unsafe behavior, starting with tmt 1.38, this plugin must
        be explicitly allowed and requires either
        ``--allow-unsafe-behavior=provision/local`` or
        ``--feeling-safe``.

    Using the plugin:

    .. code-block:: yaml

        provision:
            how: local

    .. code-block:: shell

        provision --how local

    .. note::

        ``tmt run`` is expected to be executed under a non-privileged
        user account. For some actions on the localhost, e.g.
        installation of test requirements, ``local`` will require
        elevated privileges, either by running under ``root``
        account, or by using ``sudo`` to run the sensitive commands. You
        may be asked for a password in such cases.

    .. note::

        Neither hard nor soft reboot is supported.

    .. note::

        Currently the ``TMT_SCRIPTS_DIR`` variable is not supported in
        the ``local`` provision plugin and the default scripts path is
        used instead. See issue #4081 for details.
    """

    _data_class = ProvisionLocalData
    _guest_class = GuestLocal

    _thread_safe = True

    # Guest instance
    _guest = None

    def go(self, *, logger: Optional[tmt.log.Logger] = None) -> None:
        """
        Provision the container
        """

        super().go(logger=logger)

        # Create a GuestLocal instance
        data = tmt.guest.GuestData.from_plugin(self)
        data.primary_address = 'localhost'

        data.show(verbose=self.verbosity_level, logger=self._logger)

        UB_PROVISION_LOCAL_PLUGIN.assert_is_allowed(self._logger)

        if data.hardware and data.hardware.constraint:
            self.warn("The 'local' provision plugin does not support hardware requirements.")

        self._guest = self._guest_class(
            logger=self._logger, data=data, name=self.name, parent=self.step
        )
        self._guest.start()
        self._guest.setup()

        if tmt.utils.Environment.from_environ().get(tmt.steps.scripts.SCRIPTS_DEST_DIR_VARIABLE):
            self.warn(
                f"The '{tmt.steps.scripts.SCRIPTS_DEST_DIR_VARIABLE}' variable "
                "is not supported in 'local' provision, the default scripts path "
                f"'{self._guest.scripts_path}' will be used instead."
            )
