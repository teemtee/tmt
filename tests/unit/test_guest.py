import os
import re
import time
from typing import Any, Optional, Union
from unittest.mock import MagicMock, Mock

import _pytest.logging
import _pytest.monkeypatch
import pytest
from pytest_container.container import ContainerData

import tmt.utils.feeling_safe
from tmt.guest import (
    HARD_REBOOT_BOOT_MARK_FETCH_TIMEOUT,
    AnsibleApplicable,
    Guest,
    GuestData,
    GuestSsh,
    GuestSshData,
    RebootMode,
    SSHMasterProcessFailedToStartError,
    TransferOptions,
)
from tmt.log import Logger, VerboseLoggingFunction
from tmt.steps.provision import Provision
from tmt.steps.provision.podman import GuestContainer, PodmanGuestData
from tmt.utils import (
    Command,
    CommandOutput,
    GeneralError,
    OnProcessEndCallback,
    OnProcessStartCallback,
    Path,
    ProcessExitCodes,
    RunError,
    ShellScript,
)
from tmt.utils.environment import Environment
from tmt.utils.wait import Deadline, Waiting

from . import TEST_CONTAINERS


class MockGuest(Guest):
    def reboot(
        self,
        hard: bool = False,
        command: Optional[Union[Command, ShellScript]] = None,
        waiting: Optional[Waiting] = None,
    ) -> bool:
        raise RuntimeError("Mocked but not used")

    def stop(self) -> None:
        raise RuntimeError("Mocked but not used")

    def pull(
        self,
        source: Optional[Path] = None,
        destination: Optional[Path] = None,
        options: Optional[TransferOptions] = None,
    ) -> None:
        raise RuntimeError("Mocked but not used")

    def push(
        self,
        source: Optional[Path] = None,
        destination: Optional[Path] = None,
        options: Optional[TransferOptions] = None,
        superuser: bool = False,
    ) -> None:
        raise RuntimeError("Mocked but not used")

    def execute(
        self,
        command: Union[Command, ShellScript],
        cwd: Optional[Path] = None,
        env: Optional[Environment] = None,
        friendly_command: Optional[str] = None,
        test_session: bool = False,
        tty: bool = False,
        silent: bool = False,
        log: Optional[VerboseLoggingFunction] = None,
        interactive: bool = False,
        on_process_start: Optional[OnProcessStartCallback] = None,
        on_process_end: Optional[OnProcessEndCallback] = None,
        **kwargs: Any,
    ) -> CommandOutput:
        raise RuntimeError("Mocked but not used")

    def _run_ansible(
        self,
        playbook: AnsibleApplicable,
        playbook_root: Optional[Path] = None,
        extra_args: Optional[str] = None,
        friendly_command: Optional[str] = None,
        log: Optional[VerboseLoggingFunction] = None,
        silent: bool = False,
    ) -> CommandOutput:
        raise RuntimeError("Mocked but not used")

    @property
    def is_ready(self) -> bool:
        raise RuntimeError("Mocked but not used")


def test_multihost_name(root_logger: Logger) -> None:
    assert (
        MockGuest(
            logger=root_logger, name='foo', data=GuestData(primary_address='bar')
        ).multihost_name
        == 'foo'
    )

    assert (
        MockGuest(
            logger=root_logger, name='foo', data=GuestData(primary_address='bar', role='client')
        ).multihost_name
        == 'foo (client)'
    )


@pytest.mark.parametrize(
    ('stdout', 'expected'),
    [
        (
            # no-connection-closed
            os.linesep + 'last-line' + os.linesep,
            os.linesep + 'last-line' + os.linesep,
        ),
        (
            # connection-closed-not-last-line
            os.linesep + 'Connection to 127.0.0.1 closed.' + os.linesep + 'last-line' + os.linesep,
            os.linesep + 'Connection to 127.0.0.1 closed.' + os.linesep + 'last-line' + os.linesep,
        ),
        (
            # connection-closed
            os.linesep + 'some-line' + os.linesep + 'Connection to 127.0.0.1 closed.' + os.linesep,
            os.linesep + 'some-line' + os.linesep,
        ),
        (
            # shared-connection-closed
            os.linesep
            + 'some-line'
            + os.linesep
            + 'Shared connection to 127.0.0.1 closed.'
            + os.linesep,
            os.linesep + 'some-line' + os.linesep,
        ),
    ],
    ids=(
        'no-connection-closed',
        'connection-closed-not-last-line',
        'connection-closed',
        'shared-connection-closed',
    ),
)
def test_execute_no_connection_closed(
    root_logger: Logger, stdout: str, expected: str, monkeypatch: Any
) -> None:
    step = Provision(
        plan=MagicMock(name='mock<plan>', is_dry_run=False), raw_data=[{}], logger=root_logger
    )
    guest = GuestSsh(
        logger=root_logger, parent=step, name='foo', data=GuestSshData(primary_address='bar')
    )

    monkeypatch.setattr(
        guest,
        '_prepare_command_environment',
        MagicMock(return_value=Environment()),
    )
    monkeypatch.setattr(
        guest,
        '_run_guest_command',
        MagicMock(return_value=CommandOutput(stdout=stdout, stderr=None)),
    )

    output = guest.execute(Command('some-command'), test_session=True)
    assert output.stdout == expected

    output = guest.execute(Command('some-command'))
    assert output.stdout == stdout


@pytest.mark.containers
@pytest.mark.parametrize(
    ('container',),  # noqa: PT006
    [(TEST_CONTAINERS[container_name],) for container_name in sorted(TEST_CONTAINERS.keys())],
    indirect=["container"],
    ids=[TEST_CONTAINERS[container_name].url for container_name in sorted(TEST_CONTAINERS.keys())],
)
def test_mkdtemp(
    container: ContainerData,
    guest: GuestContainer,
    root_logger: Logger,
    caplog: _pytest.logging.LogCaptureFixture,
) -> None:
    guest.execute(ShellScript('mkdir -p /tmp/qux'))

    with guest.mkdtemp(
        prefix='bar',
        template='XXXXXXbazXXXXXX',
        parent=Path('/tmp/qux'),
    ) as path:
        guest.execute(ShellScript(f'ls -al {path}'))

    with pytest.raises(RunError) as exc_context:
        guest.execute(ShellScript(f'ls -al {path}'))

    assert re.match(r'(?i).*?No such file or directory.*', exc_context.value.stderr or '')


class TestPodmanNetworkSetup:
    """Tests for GuestContainer._setup_network() method"""

    @pytest.fixture
    def mock_provision_setup(self) -> Mock:
        """Create a mock provision step with proper attributes"""
        mock_provision = Mock(spec=Provision)
        mock_provision.run_workdir.name = 'test-run-123'
        mock_provision.plan = Mock()
        mock_provision.plan.pathless_safe_name = 'test-plan'
        return mock_provision

    @pytest.fixture
    def mock_shared_provision_setup(self) -> Mock:
        """Create a mock provision step for multi-guest testing"""
        mock_provision = Mock(spec=Provision)
        mock_provision.run_workdir.name = 'shared-run-123'
        mock_provision.plan = Mock()
        mock_provision.plan.pathless_safe_name = 'shared-plan'
        return mock_provision

    def test_setup_network_success(self, root_logger: Logger, mock_provision_setup: Mock) -> None:
        """Test successful network creation"""
        # Create GuestContainer instance
        guest_data = PodmanGuestData(image='fedora:latest')
        guest = GuestContainer(
            logger=root_logger, data=guest_data, name='test-container', parent=mock_provision_setup
        )

        # Mock the podman method
        guest.podman = Mock(return_value=CommandOutput(stdout='', stderr=''))

        # Call _setup_network
        result = guest._setup_network()

        # Verify network name is set correctly
        assert guest.network == 'tmt-test-run-123-test-plan-network'

        # Verify podman network create was called
        guest.podman.assert_called_once()
        call_args = guest.podman.call_args
        assert call_args is not None
        args, kwargs = call_args
        assert len(args) == 1
        assert args[0]._command == ['network', 'create', 'tmt-test-run-123-test-plan-network']
        assert kwargs == {'message': "Create network 'tmt-test-run-123-test-plan-network'."}

        # Verify return value
        assert result == ['--network', 'tmt-test-run-123-test-plan-network']

    def test_setup_network_multi_guest_same_provision(
        self, root_logger: Logger, mock_shared_provision_setup: Mock
    ) -> None:
        """Test scenario where all guests share the same network"""
        # Create multiple guests for the same provision step
        guests = []
        for i in range(3):
            guest_data = PodmanGuestData(image='fedora:latest')
            guest = GuestContainer(
                logger=root_logger,
                data=guest_data,
                name=f'guest-{i}',
                parent=mock_shared_provision_setup,
            )
            guests.append(guest)

        # Mock podman calls - first succeeds, subsequent calls get "already exists"
        run_error = RunError(
            'Network creation failed',
            Command('network', 'create', 'test-network'),
            1,
            stdout='',
            stderr='Error: network already exists',
        )

        # Use side_effect with a list: first call succeeds, subsequent calls raise error
        shared_podman_mock = Mock(
            side_effect=[
                CommandOutput(stdout='', stderr=''),  # First call succeeds
                run_error,  # Second call raises error
                run_error,  # Third call raises error
            ]
        )

        # All guests share the same mock to simulate the real-world scenario
        for guest in guests:
            guest.podman = shared_podman_mock
            guest.debug = Mock()

        # Setup networks for all guests and verify behavior immediately
        results = []
        expected_network = 'tmt-shared-run-123-shared-plan-network'
        expected_args = ['--network', expected_network]

        for i, guest in enumerate(guests):
            result = guest._setup_network()
            results.append(result)

            # Verify network name is set correctly
            assert guest.network == expected_network
            # Verify return value
            assert result == expected_args

            # Verify subsequent guests handle "already exists" gracefully
            if i > 0:  # For guests after the first one
                guest.debug.assert_called_once_with(
                    f"Network '{expected_network}' already exists.", level=3
                )

        # Verify first guest creates the network
        call_args = guests[0].podman.call_args
        assert call_args is not None
        args, kwargs = call_args
        assert len(args) == 1
        assert args[0]._command == ['network', 'create', expected_network]
        assert kwargs == {'message': f"Create network '{expected_network}'."}

        # Verify all calls happened (3 total: 1 success + 2 errors)
        assert shared_podman_mock.call_count == 3

    def test_setup_network_with_custom_prefix(
        self, root_logger: Logger, mock_provision_setup: Mock, monkeypatch
    ) -> None:
        """Test network creation with custom prefix for collision avoidance"""
        monkeypatch.setenv("TMT_PLUGIN_PROVISION_CONTAINER_NETWORK_PREFIX", "tf-pipeline-456")

        guest_data = PodmanGuestData(image='fedora:latest', network_prefix='tf-pipeline-456')
        guest = GuestContainer(
            logger=root_logger, data=guest_data, name='test-container', parent=mock_provision_setup
        )

        # Mock the podman method
        guest.podman = Mock(return_value=CommandOutput(stdout='', stderr=''))

        # Call _setup_network
        result = guest._setup_network()

        # Verify network name includes the custom prefix
        expected_network = 'tf-pipeline-456tmt-test-run-123-test-plan-network'
        assert guest.network == expected_network

        # Verify podman network create was called with prefixed name
        guest.podman.assert_called_once()
        call_args = guest.podman.call_args
        assert call_args is not None
        args, kwargs = call_args
        assert len(args) == 1
        assert args[0]._command == ['network', 'create', expected_network]
        assert kwargs == {'message': f"Create network '{expected_network}'."}

        # Verify return value includes prefixed network name
        assert result == ['--network', expected_network]


@pytest.mark.parametrize(
    'option',
    [
        'ProxyCommand=echo',  # canonical casing, '=' separator
        'PROXYCOMMAND=echo',  # all-caps
        'ProxyCommand echo',  # space separator
        'proxycommand echo',  # space separator, lowercase
        ' ProxyCommand=echo',  # leading space
    ],
)
def test_unsafe_ssh_option_case_and_separator(
    root_logger: Logger, option: str, monkeypatch: _pytest.monkeypatch.MonkeyPatch
) -> None:
    """Unsafe option check is case-insensitive and handles both '=' and space separators."""
    step = Provision(
        plan=MagicMock(name='mock<plan>', is_dry_run=False), raw_data=[{}], logger=root_logger
    )
    guest = GuestSsh(
        logger=root_logger,
        parent=step,
        name='foo',
        data=GuestSshData(primary_address='bar', ssh_option=[option]),
    )

    monkeypatch.setattr(tmt.utils.feeling_safe, 'ALLOWED_BEHAVIORS', set())

    with pytest.raises(GeneralError, match='--feeling-safe'):
        _ = guest._ssh_options


class RebootMockGuest(MockGuest):
    """
    Guest mock for testing :py:meth:`Guest.perform_reboot`.

    Reports ``btime`` from an in-memory ``/proc/stat``, and records all
    :py:meth:`execute` calls. Exceptions listed in :py:attr:`execute_errors`
    are raised by :py:meth:`execute`, one per call, before the ``/proc/stat``
    output is returned.
    """

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)

        #: Value of ``btime`` the guest reports.
        self.boot_time: str = '1000'

        #: Exceptions to be raised by upcoming :py:meth:`execute` calls.
        self.execute_errors: list[Exception] = []

        #: All :py:meth:`execute` calls, as ``command`` and keyword arguments.
        self.execute_calls: list[dict[str, Any]] = []

        #: When set, every :py:meth:`execute` call fails as if the guest
        #: were unreachable.
        self.unreachable: bool = False

        #: Delay, in seconds, applied to the next :py:meth:`execute` call.
        self.execute_delay: float = 0.0

    def execute(
        self,
        command: Union[Command, ShellScript],
        cwd: Optional[Path] = None,
        env: Optional[Environment] = None,
        friendly_command: Optional[str] = None,
        test_session: bool = False,
        tty: bool = False,
        silent: bool = False,
        log: Optional[VerboseLoggingFunction] = None,
        interactive: bool = False,
        on_process_start: Optional[OnProcessStartCallback] = None,
        on_process_end: Optional[OnProcessEndCallback] = None,
        **kwargs: Any,
    ) -> CommandOutput:
        if self.execute_delay:
            time.sleep(self.execute_delay)
            self.execute_delay = 0.0

        self.execute_calls.append({'command': command, 'kwargs': kwargs})

        if self.unreachable:
            assert isinstance(command, Command)
            raise RunError('Connection lost', command, 255)

        if self.execute_errors:
            raise self.execute_errors.pop(0)

        return CommandOutput(stdout=f'cpu  1 2 3 4 5 6 7 8\nbtime {self.boot_time}\n', stderr=None)


def _reboot_guest(root_logger: Logger) -> RebootMockGuest:
    return RebootMockGuest(logger=root_logger, name='foo', data=GuestData(primary_address='bar'))


def test_perform_reboot_hard_waits_for_new_boot_mark(root_logger: Logger) -> None:
    """Hard reboot ends only after the boot mark of the guest changes."""

    guest = _reboot_guest(root_logger)

    def reboot() -> None:
        guest.boot_time = '2000'

    assert guest.perform_reboot(
        RebootMode.HARD, reboot, Waiting(deadline=Deadline.from_seconds(10), tick=0.1)
    )

    # The boot mark was read before the reboot, bounded by the hard reboot
    # boot mark fetch timeout.
    assert 0 < guest.execute_calls[0]['kwargs']['timeout'] <= HARD_REBOOT_BOOT_MARK_FETCH_TIMEOUT


def test_perform_reboot_hard_detects_missing_reboot(root_logger: Logger) -> None:
    """Hard reboot does not succeed when the guest does not reboot."""

    guest = _reboot_guest(root_logger)

    assert not guest.perform_reboot(
        RebootMode.HARD, lambda: None, Waiting(deadline=Deadline.from_seconds(0.5), tick=0.1)
    )


def test_perform_reboot_hard_falls_back_when_boot_mark_unreadable(root_logger: Logger) -> None:
    """Hard reboot falls back to reachability when the boot mark cannot be read."""

    guest = _reboot_guest(root_logger)
    guest.execute_errors.append(
        RunError(
            'Command timed out',
            Command('cat', '/proc/stat'),
            ProcessExitCodes.TIMEOUT,
        )
    )

    # The "reboot" action does not change the boot mark. With the boot mark
    # unknown, the first successful fetch means the guest is reachable again,
    # preserving the reachability-only behavior for unresponsive guests.
    assert guest.perform_reboot(
        RebootMode.HARD, lambda: None, Waiting(deadline=Deadline.from_seconds(10), tick=0.1)
    )


def test_perform_reboot_hard_falls_back_when_master_start_fails(root_logger: Logger) -> None:
    """Hard reboot falls back when the SSH master process fails to start."""

    guest = _reboot_guest(root_logger)
    guest.execute_errors.append(SSHMasterProcessFailedToStartError())

    assert guest.perform_reboot(
        RebootMode.HARD, lambda: None, Waiting(deadline=Deadline.from_seconds(10), tick=0.1)
    )


def test_perform_reboot_hard_fails_when_guest_never_returns(root_logger: Logger) -> None:
    """Hard reboot of a guest that never returns fails after the wait."""

    guest = _reboot_guest(root_logger)
    guest.execute_errors.append(SSHMasterProcessFailedToStartError())
    guest.unreachable = True

    assert not guest.perform_reboot(
        RebootMode.HARD, lambda: None, Waiting(deadline=Deadline.from_seconds(0.5), tick=0.1)
    )


def test_perform_reboot_hard_restarts_waiting_clock(root_logger: Logger) -> None:
    """The hard reboot wait deadline is not consumed by the boot mark fetch."""

    guest = _reboot_guest(root_logger)
    guest.execute_delay = 0.6
    guest.execute_errors.append(
        RunError(
            'Command timed out',
            Command('cat', '/proc/stat'),
            ProcessExitCodes.TIMEOUT,
        )
    )

    # The pre-reboot fetch takes longer than the whole wait budget. Without
    # restarting the waiting clock after the fetch, the deadline would be
    # already spent when the reboot is triggered, and the reboot would fail
    # even though the guest is reachable.
    assert guest.perform_reboot(
        RebootMode.HARD, lambda: None, Waiting(deadline=Deadline.from_seconds(0.5), tick=0.1)
    )


def test_perform_reboot_soft_waits_for_new_boot_mark(root_logger: Logger) -> None:
    """Soft reboot ends only after the boot mark of the guest changes."""

    guest = _reboot_guest(root_logger)

    def reboot() -> None:
        guest.boot_time = '2000'

    assert guest.perform_reboot(
        RebootMode.SOFT, reboot, Waiting(deadline=Deadline.from_seconds(10), tick=0.1)
    )

    # The soft reboot boot mark fetch is not bounded by the hard reboot
    # timeout.
    assert guest.execute_calls[0]['kwargs']['timeout'] is None


def test_perform_reboot_soft_detects_missing_reboot(root_logger: Logger) -> None:
    """Soft reboot does not succeed when the guest does not reboot."""

    guest = _reboot_guest(root_logger)

    assert not guest.perform_reboot(
        RebootMode.SOFT, lambda: None, Waiting(deadline=Deadline.from_seconds(0.5), tick=0.1)
    )
