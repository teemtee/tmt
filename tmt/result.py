import enum
from datetime import UTC, datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any, Callable, Optional, cast

import fmf.utils

import tmt.container
import tmt.log
import tmt.utils
from tmt.checks import CheckEvent, CheckResultInterpret
from tmt.container import SerializableContainer, container, field
from tmt.utils import GeneralError, Path
from tmt.utils.themes import style

if TYPE_CHECKING:
    import tmt.base.core
    import tmt.guest
    import tmt.steps.execute


class ResultOutcome(enum.StrEnum):
    # TODO: The order does not seem right
    PENDING = enum.auto()
    SKIP = enum.auto()
    INFO = enum.auto()
    PASS = enum.auto()
    WARN = enum.auto()
    FAIL = enum.auto()
    ERROR = enum.auto()

    # Note: we cannot use functools.total_ordering because `str` defines all comparators
    # Note: _sort_order_ is present, but typing is not aware of it
    def __gt__(self, other: "ResultOutcome") -> bool:  # type: ignore[override]
        assert isinstance(other, ResultOutcome)
        return self._sort_order_ > other._sort_order_  # type: ignore[no-any-return,attr-defined]

    def __lt__(self, other: "ResultOutcome") -> bool:  # type: ignore[override]
        assert isinstance(other, ResultOutcome)
        return self._sort_order_ < other._sort_order_  # type: ignore[no-any-return,attr-defined]

    def __ge__(self, other: "ResultOutcome") -> bool:  # type: ignore[override]
        assert isinstance(other, ResultOutcome)
        return self._sort_order_ >= other._sort_order_  # type: ignore[no-any-return,attr-defined]

    def __le__(self, other: "ResultOutcome") -> bool:  # type: ignore[override]
        assert isinstance(other, ResultOutcome)
        return self._sort_order_ <= other._sort_order_  # type: ignore[no-any-return,attr-defined]

    @classmethod
    def from_spec(cls, spec: str) -> 'ResultOutcome':
        try:
            return ResultOutcome(spec)
        except ValueError as error:
            raise tmt.utils.SpecificationError(
                f"Invalid partial custom result '{spec}'."
            ) from error

    def merge_check_results(self, *check_results: "ResultOutcome") -> "ResultOutcome":
        # Special case if test did not run
        if self in (ResultOutcome.PENDING, ResultOutcome.SKIP):
            # A check failure is a failure
            if any(check >= ResultOutcome.WARN for check in check_results):
                return max(check_results)
            # Otherwise keep the state in pending or skip
            return self
        # Otherwise the normal logic of highest result is reported
        return max([self, *check_results])


# Cannot subclass enums :/
# https://docs.python.org/3/library/enum.html#restricted-enum-subclassing
class ResultInterpret(enum.StrEnum):
    # These are "inherited" from ResultOutcome
    PASS = enum.auto()
    FAIL = enum.auto()
    INFO = enum.auto()
    WARN = enum.auto()
    ERROR = enum.auto()

    # Special interpret values
    RESPECT = enum.auto()
    XFAIL = enum.auto()
    CUSTOM = enum.auto()
    RESTRAINT = enum.auto()

    @classmethod
    def is_result_outcome(cls, value: 'ResultInterpret') -> bool:
        return value.name in list(ResultOutcome.__members__.keys())

    @classmethod
    def from_spec(cls, spec: str) -> 'ResultInterpret':
        try:
            return ResultInterpret(spec)
        except ValueError as error:
            raise tmt.utils.SpecificationError(
                f"Invalid result interpretation '{spec}'."
            ) from error

    @classmethod
    def normalize(
        cls,
        key_address: str,
        value: Any,
        logger: tmt.log.Logger,
    ) -> 'ResultInterpret':
        if isinstance(value, ResultInterpret):
            return value

        if isinstance(value, str):
            return cls.from_spec(value)

        raise tmt.utils.SpecificationError(
            f"Invalid result interpretation '{value}' at {key_address}."
        )


#: A type of collection IDs tracked for a single result.
ResultIds = dict[str, Optional[str]]

#: Raw result as written in a YAML file. A dictionary, but for now
#: the actual keys are not important.
RawResult = Any


@container
class ResultGuestData(SerializableContainer):
    """
    Describes what tmt knows about a guest the result was produced on
    """

    name: str = f'{tmt.utils.DEFAULT_NAME}-0'
    role: Optional[str] = None
    primary_address: Optional[str] = None

    @classmethod
    def from_guest(cls, *, guest: 'tmt.guest.Guest') -> 'ResultGuestData':
        """
        Create a guest data for a result from a :py:class:`Guest` instance.

        A helper for extracting interesting guest data from a given guest.

        :param guest: a guest instance to describe.
        """

        return ResultGuestData(
            name=guest.name,
            role=guest.role,
            primary_address=guest.primary_address,
        )

    @classmethod
    def from_test_invocation(
        cls, *, invocation: 'tmt.steps.execute.TestInvocation'
    ) -> 'ResultGuestData':
        """
        Create a guest data for a result from a test invocation.

        A helper for extracting interesting guest data from a given test
        invocation.

        :param invocation: a test invocation capturing the test run and results.
        """

        return cls.from_guest(guest=invocation.guest)


# This needs to be a stand-alone function because of the import of `tmt.base.core`.
# It cannot be imported on module level because of circular dependency.
def _unserialize_fmf_id(serialized: 'tmt.base.core._RawFmfId') -> 'tmt.base.core.FmfId':
    from tmt.base.core import FmfId

    return FmfId.from_spec(serialized)


def _unserialize_timestamp(value: Any) -> Optional[datetime]:
    """
    Unserialize a result timestamp from serialized ``str`` or YAML ``datetime``.
    """

    if value is None:
        return None

    # YAML loaders turn unquoted full timestamps into ``datetime`` (or
    # ``ruamel.yaml.timestamp.TimeStamp``) instances; check ``datetime``
    # before rejecting non-strings because ``datetime`` subclasses ``date``.
    if isinstance(value, datetime):
        parsed = datetime(
            value.year,
            value.month,
            value.day,
            value.hour,
            value.minute,
            value.second,
            value.microsecond,
            tzinfo=UTC if value.tzinfo is None else value.tzinfo,
            fold=value.fold,
        )
        offset = parsed.utcoffset()
        if offset is None or offset % timedelta(minutes=1) != timedelta(0):
            raise tmt.utils.SpecificationError(f"Malformed timestamp '{value}'.")
        tzname = parsed.tzname()
        if (
            isinstance(parsed.tzinfo, timezone)
            and tzname is not None
            and tzname.startswith(('+', '-'))
            and tmt.utils._TIMESTAMP_OFFSET_PATTERN.fullmatch(tzname) is None
        ):
            raise tmt.utils.SpecificationError(f"Malformed timestamp '{value}'.")
        return parsed

    if not isinstance(value, str):
        raise tmt.utils.SpecificationError(f"Malformed timestamp '{value}'.")

    return tmt.utils.parse_timestamp(value)


def _unserialize_duration(value: Any) -> Optional[timedelta]:
    """
    Unserialize a result duration string into ``timedelta``.
    """

    if value is None:
        return None

    if not isinstance(value, str):
        raise tmt.utils.SpecificationError(f"Malformed duration '{value}'.")

    return tmt.utils.parse_duration(value)


@container
class BaseResult(SerializableContainer):
    """
    Describes what tmt knows about a result
    """

    name: str
    result: ResultOutcome = field(
        default=ResultOutcome.PASS,
        serialize=lambda result: result.value,
        unserialize=ResultOutcome.from_spec,
    )
    original_result: ResultOutcome = field(
        default=ResultOutcome.PASS,
        serialize=lambda result: result.value,
        unserialize=ResultOutcome.from_spec,
    )
    note: list[str] = field(
        default_factory=cast(Callable[[], list[str]], list),
        unserialize=lambda value: [] if value is None else value,
    )
    log: list[Path] = field(
        default_factory=cast(Callable[[], list[Path]], list),
        serialize=lambda logs: [str(log) for log in logs],
        unserialize=lambda value: [Path(log) for log in value],
    )

    start_time: Optional[datetime] = field(
        default=cast(Optional[datetime], None),
        serialize=lambda value: None if value is None else tmt.utils.format_timestamp(value),
        unserialize=_unserialize_timestamp,
    )
    end_time: Optional[datetime] = field(
        default=cast(Optional[datetime], None),
        serialize=lambda value: None if value is None else tmt.utils.format_timestamp(value),
        unserialize=_unserialize_timestamp,
    )
    duration: Optional[timedelta] = field(
        default=cast(Optional[timedelta], None),
        serialize=lambda value: None if value is None else tmt.utils.format_duration(value),
        unserialize=_unserialize_duration,
    )

    def __post_init__(self) -> None:
        self.original_result = self.result

    @property
    def printable_note(self) -> str:
        return ', '.join(self.note)

    @property
    def failure_logs(self) -> list[Path]:
        """
        Return paths to all failure logs from the result
        """

        if self.result not in (ResultOutcome.FAIL, ResultOutcome.ERROR, ResultOutcome.WARN):
            return []

        return list(
            {path for path in self.log if path.name == tmt.steps.execute.TEST_FAILURES_FILENAME}
        )


@container
class CheckResult(BaseResult):
    """
    Describes what tmt knows about a single test check result
    """

    event: CheckEvent = field(
        default=CheckEvent.BEFORE_TEST,
        serialize=lambda event: event.value,
        unserialize=CheckEvent.from_spec,
    )

    def to_subcheck(self) -> 'SubCheckResult':
        """
        Convert check to a tmt SubCheckResult
        """

        return SubCheckResult.from_serialized(self.to_serialized())


@container
class SubCheckResult(CheckResult):
    """
    Describes what tmt knows about a single subtest check result.

    It does not contain any additional fields; it simply defines a type to
    easily differentiate between a :py:class:`tmt.result.CheckResult` and a
    ``CheckResult`` located within a result phase.
    """


@container
class SubResult(BaseResult):
    """
    Describes what tmt knows about a single test subresult
    """

    check: list[SubCheckResult] = field(
        default_factory=cast(Callable[[], list[SubCheckResult]], list),
        serialize=lambda results: [result.to_serialized() for result in results],
        unserialize=lambda serialized: [
            SubCheckResult.from_serialized(check) for check in serialized
        ],
    )

    @property
    def failure_logs(self) -> list[Path]:
        """
        Return paths to all failure logs from the result
        """

        failure_logs = super().failure_logs
        for check in self.check:
            failure_logs += check.failure_logs
        return list(set(failure_logs))


@container
class PhaseResult(BaseResult):
    """
    Describes what tmt knows about result of individual phases, e.g. prepare ansible
    """

    guest: ResultGuestData = field(
        default_factory=ResultGuestData,
        serialize=lambda value: value.to_serialized(),
        unserialize=lambda serialized: ResultGuestData.from_serialized(serialized),
    )


@container
class Result(BaseResult):
    """
    Describes what tmt knows about a single test result
    """

    serial_number: int = 0
    web_link: Optional[str] = None
    fmf_id: Optional['tmt.base.core.FmfId'] = field(
        default=cast(Optional['tmt.base.core.FmfId'], None),
        serialize=lambda fmf_id: fmf_id.to_minimal_spec() if fmf_id is not None else {},
        unserialize=_unserialize_fmf_id,
    )
    context: tmt.utils.FmfContext = field(
        default_factory=tmt.utils.FmfContext,
        serialize=lambda context: context.to_spec(),
        unserialize=lambda serialized: tmt.utils.FmfContext(serialized),
    )
    ids: ResultIds = field(default_factory=cast(Callable[[], ResultIds], dict))
    guest: ResultGuestData = field(
        default_factory=ResultGuestData,
        serialize=lambda value: value.to_serialized(),
        unserialize=lambda serialized: ResultGuestData.from_serialized(serialized),
    )

    subresult: list[SubResult] = field(
        default_factory=cast(Callable[[], list[SubResult]], list),
        serialize=lambda results: [result.to_serialized() for result in results],
        unserialize=lambda serialized: [
            SubResult.from_serialized(subresult) for subresult in serialized
        ],
    )

    check: list[CheckResult] = field(
        default_factory=cast(Callable[[], list[CheckResult]], list),
        serialize=lambda results: [result.to_serialized() for result in results],
        unserialize=lambda serialized: [
            CheckResult.from_serialized(check) for check in serialized
        ],
    )
    data_path: Optional[Path] = field(
        default=cast(Optional[Path], None),
        serialize=lambda path: None if path is None else str(path),
        unserialize=lambda value: None if value is None else Path(value),
    )

    @classmethod
    def from_test_invocation(
        cls,
        *,
        invocation: 'tmt.steps.execute.TestInvocation',
        result: ResultOutcome,
        note: Optional[list[str]] = None,
        ids: Optional[ResultIds] = None,
        log: Optional[list[Path]] = None,
        subresult: Optional[list[SubResult]] = None,
    ) -> 'Result':
        """
        Create a result from a test invocation.

        A helper for extracting interesting data from a given test invocation.
        While it's perfectly possible to go directly through ``Result(...)``,
        most of the time a result stems from a particular test invocation
        captured by a :py:class:`TestInvocation` instance.

        :param invocation: a test invocation capturing the test run and results.
        :param result: actual test outcome. It will be interpreted according to
            :py:attr:`Test.result` key (see
            https://tmt.readthedocs.io/en/stable/spec/tests.html#result).
        :param note: optional result notes.
        :param ids: additional test IDs. They will be added to IDs extracted
            from the test.
        :param log: optional list of test logs.
        """

        _result = Result(
            name=invocation.test.name,
            serial_number=invocation.test.serial_number,
            web_link=invocation.test.web_link(),
            fmf_id=invocation.test.fmf_id,
            context=invocation.phase.step.plan.fmf_context,
            result=result,
            note=note or [],
            start_time=invocation.stopwatch.start_time,
            end_time=invocation.stopwatch.end_time,
            duration=invocation.stopwatch.duration,
            ids={**invocation.test.ids, **(ids or {})},
            log=log or [],
            guest=ResultGuestData.from_test_invocation(invocation=invocation),
            data_path=invocation.relative_test_data_path,
            subresult=subresult or [],
            check=invocation.check_results or [],
        )

        interpret_checks = {check.how: check.result for check in invocation.test.check}

        return _result.interpret_result(invocation.test.result, interpret_checks)

    def interpret_check_result(
        self,
        check_name: str,
        interpret_checks: dict[str, CheckResultInterpret],
    ) -> ResultOutcome:
        """
        Aggregate all checks of given name and interpret the outcome

        :param check_name: name of the check to be aggregated
        :param interpret_checks: mapping of check:how and its result interpret
        :returns: :py:class:`ResultOutcome` instance with the interpreted result
        """

        # Reduce all check outcomes into a single worst outcome
        reduced_outcome = max(check.result for check in self.check if check.name == check_name)

        # Now let's handle the interpretation
        interpret = interpret_checks[check_name]
        interpreted_outcome = reduced_outcome

        if interpret == CheckResultInterpret.RESPECT:
            if interpreted_outcome == ResultOutcome.FAIL:
                self.note.append(f"check '{check_name}' failed")

        elif interpret == CheckResultInterpret.INFO:
            interpreted_outcome = ResultOutcome.INFO
            self.note.append(f"check '{check_name}' is informational")

        elif interpret == CheckResultInterpret.XFAIL:
            if reduced_outcome == ResultOutcome.PASS:
                interpreted_outcome = ResultOutcome.FAIL
                self.note.append(f"check '{check_name}' did not fail as expected")

            if reduced_outcome == ResultOutcome.FAIL:
                interpreted_outcome = ResultOutcome.PASS
                self.note.append(f"check '{check_name}' failed as expected")

        return interpreted_outcome

    def interpret_result(
        self,
        interpret: ResultInterpret,
        interpret_checks: dict[str, CheckResultInterpret],
    ) -> 'Result':
        """
        Interpret result according to a given interpretation instruction.

        Inspect and possibly modify :py:attr:`result` and :py:attr:`note`
        attributes, following the ``interpret`` value.

        :param interpret: how to interpret current result.
        :param interpret_checks: mapping of check:how and its result interpret
        :returns: :py:class:`Result` instance containing the updated result.
        """

        if interpret not in ResultInterpret:
            raise tmt.utils.SpecificationError(
                f"Invalid result '{interpret.value}' in test '{self.name}'."
            )

        if interpret == ResultInterpret.CUSTOM:
            return self

        # Interpret check results (aggregated by the check name)
        check_outcomes: list[ResultOutcome] = [
            self.interpret_check_result(check_name, interpret_checks)
            for check_name in tmt.utils.uniq([check.name for check in self.check])
        ]

        # Aggregate check results with the main test result
        self.result = self.result.merge_check_results(*check_outcomes)

        # Override result with result outcome provided by user
        if interpret not in (ResultInterpret.RESPECT, ResultInterpret.XFAIL):
            self.result = ResultOutcome(interpret.value)
            self.note.append(f"test result overridden: {self.result.value}")

            # Add original result to note if the result has changed
            if self.result != self.original_result:
                self.note.append(f"original test result: {self.original_result.value}")

            return self

        # Handle the expected fail
        if interpret == ResultInterpret.XFAIL:
            if self.result == ResultOutcome.PASS:
                self.result = ResultOutcome.FAIL
                self.note.append("test was expected to fail")

            elif self.result == ResultOutcome.FAIL:
                self.result = ResultOutcome.PASS
                self.note.append("test failed as expected")

        # Add original result to note if the result has changed
        if self.result != self.original_result:
            self.note.append(f"original test result: {self.original_result.value}")

        return self

    def to_subresult(self) -> 'SubResult':
        """
        Convert result to tmt subresult
        """
        options = [
            tmt.container.key_to_option(key) for key in tmt.container.container_keys(SubResult)
        ]

        return SubResult.from_serialized(
            {option: value for option, value in self.to_serialized().items() if option in options}
        )

    @staticmethod
    def total(results: list['Result']) -> dict[ResultOutcome, int]:
        """
        Return dictionary with total stats for given results
        """

        stats = dict.fromkeys(ResultOutcome, 0)

        for result in results:
            stats[result.result] += 1
        return stats

    @staticmethod
    def summary(results: list['Result']) -> str:
        """
        Prepare a nice human summary of provided results
        """

        stats = Result.total(results)
        comments = []
        if stats.get(ResultOutcome.PASS):
            passed = ' ' + style('passed', fg='green')
            comments.append(fmf.utils.listed(stats[ResultOutcome.PASS], 'test') + passed)
        if stats.get(ResultOutcome.FAIL):
            failed = ' ' + style('failed', fg='red')
            comments.append(fmf.utils.listed(stats[ResultOutcome.FAIL], 'test') + failed)
        if stats.get(ResultOutcome.SKIP):
            skipped = ' ' + style('skipped', fg='bright_black')
            comments.append(fmf.utils.listed(stats[ResultOutcome.SKIP], 'test') + skipped)
        if stats.get(ResultOutcome.INFO):
            count, comment = fmf.utils.listed(stats[ResultOutcome.INFO], 'info').split()
            comments.append(count + ' ' + style(comment, fg='blue'))
        if stats.get(ResultOutcome.WARN):
            count, comment = fmf.utils.listed(stats[ResultOutcome.WARN], 'warn').split()
            comments.append(count + ' ' + style(comment, fg='yellow'))
        if stats.get(ResultOutcome.ERROR):
            count, comment = fmf.utils.listed(stats[ResultOutcome.ERROR], 'error').split()
            comments.append(count + ' ' + style(comment, fg='magenta'))
        if stats.get(ResultOutcome.PENDING):
            count, comment = str(stats[ResultOutcome.PENDING]), 'pending'
            comments.append(count + ' ' + style(comment, fg='cyan'))
        # FIXME: cast() - https://github.com/teemtee/fmf/issues/185
        return cast(str, fmf.utils.listed(comments or ['no results found']))

    @property
    def failure_logs(self) -> list[Path]:
        """
        Return paths to all failure logs from the result
        """

        failure_logs = super().failure_logs
        for check in self.check:
            failure_logs += check.failure_logs
        return list(set(failure_logs))


def results_to_exit_code(results: list[Result], execute_enabled: bool = True) -> int:
    """
    Map results to a tmt exit code
    """

    from tmt.cli import TmtExitCode

    stats = Result.total(results)

    # Quoting the specification:

    # "No test results found."
    if sum(stats.values()) == 0:
        return TmtExitCode.NO_RESULTS_FOUND

    # "Errors occurred during test execution."
    if stats[ResultOutcome.ERROR]:
        return TmtExitCode.ERROR

    # "There was a fail or warn identified, but no error."
    if stats[ResultOutcome.FAIL] + stats[ResultOutcome.WARN]:
        return TmtExitCode.FAIL

    # "Tests were executed, and all reported the ``skip`` result."
    if sum(stats.values()) == stats[ResultOutcome.SKIP]:
        return TmtExitCode.ALL_TESTS_SKIPPED

    # "No errors or fails, but there are pending tests."
    if execute_enabled and stats[ResultOutcome.PENDING]:
        return TmtExitCode.ERROR

    # "At least one test passed, there was no fail, warn or error."
    if (
        sum(stats.values())
        == stats[ResultOutcome.PASS]
        + stats[ResultOutcome.INFO]
        + stats[ResultOutcome.SKIP]
        + stats[ResultOutcome.PENDING]
    ):
        return TmtExitCode.SUCCESS

    raise GeneralError("Unhandled combination of test result.")


def save_failures(
    invocation: 'tmt.steps.execute.TestInvocation', directory: Path, failures: list[str]
) -> Path:
    """
    Save test failures to a file.

    :param invocation: test invocation.
    :param directory: directory to save the file in.
    :param failures: list of failures to save.
    """

    path = directory / tmt.steps.execute.TEST_FAILURES_FILENAME

    try:
        existing_failures: list[str] = tmt.utils.yaml_to_list(invocation.phase.read(path))
    except tmt.utils.FileError:
        existing_failures = []

    existing_failures += failures

    invocation.phase.write(path, tmt.utils.to_yaml(existing_failures))
    return path.relative_to(invocation.phase.step_workdir)
