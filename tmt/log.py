"""
tmt's logging subsystem.

Adds a layer on top of Python's own :py:mod:`logging` subsystem. This layer implements the desired
verbosity and debug levels, colorization, formatting, verbosity inheritance and other features used
by tmt commands and code.

The main workhorses are :py:class:`Logger` instances. Each instance wraps a particular
:py:class:`logging.Logger` instance - usually there's a chain of such instances, with the root one
having console and logfile handlers attached. tmt's log verbosity/debug/quiet features are handled
on our side, with the use of :py:class:`logging.Filter` classes.

A custom :py:class:`LogRecord` class is used to "connect the dots": message formatting happens
in formatters, when invoked by handlers, and our formatting is very custom, depends on many
parameters stored in ``record.details`` field. Since the default or 3rd party formatters are not
aware of this special formatting, they would most likely end up with a broken or incomplete
message. Therefore we are asking all loggers to use our custom ``LogRecord`` class which knows
how to handle ``record.details`` field when it's present.

``Logger`` instances can be cloned and modified, to match various levels of tmt's runtime class
tree - ``tmt`` spawns a "root logger" from which a new one is cloned - and indented by one extra
level - for ``Run`` instance, and so on. This way, every object in tmt's hierarchy uses a given
logger, which may have its own specific settings, and, in the future, possibly also handlers for
special output channels.

While tmt recognizes several levels of verbosity (``-v``) and debugging (``-d``), all messages
emitted by :py:meth:`Logger.info` and :py:meth:`Logger.debug` use a single logging level,
``INFO`` or ``DEBUG``, respectively. The level of verbosity and debugging is then handled by a
special :py:class:`logging.Filter`` classes. This allows different levels when logging to console
but all-capturing log files while keeping implementation simple - the other option would be
managing handlers themselves, which would be very messy given the propagation of messages.
"""

import copy
import enum
import io
import itertools
import logging
import sys
import textwrap
import typing
from typing import (
    TYPE_CHECKING,
    Any,
    Callable,
    Literal,
    NoReturn,
    Optional,
    Protocol,
    Self,
    TextIO,
    TypeAlias,
    TypeGuard,
    Union,
    cast,
    override,
)

from ruamel.yaml import YAML

from tmt._compat.pathlib import Path
from tmt._compat.warnings import deprecated
from tmt.container import SpecBasedContainer, container, simple_field

if TYPE_CHECKING:
    import tmt.cli
    import tmt.utils
    import tmt.utils.environment
    import tmt.utils.themes

# Log in workdir
LOG_FILENAME = 'log.txt'

# Hierarchy indent
INDENT = 4

#: A type of verbosity level values accepted by logging functions.
VerbosityLevel: 'TypeAlias' = Literal[0, 1, 2, 3]

#: A type of debug level values accepted by logging functions.
DebugLevel: 'TypeAlias' = Literal[0, 1, 2, 3]

#: Supported verbosity levels.
VERBOSITY_LEVELS: tuple[VerbosityLevel, ...] = tuple(typing.get_args(VerbosityLevel))

#: Supported debug levels.
DEBUG_LEVELS: tuple[DebugLevel, ...] = tuple(typing.get_args(DebugLevel))

DEFAULT_VERBOSITY_LEVEL: VerbosityLevel = 0
DEFAULT_DEBUG_LEVEL: DebugLevel = 0


class Topic(enum.Enum):
    #: Metadata key normalization.
    KEY_NORMALIZATION = 'key-normalization'

    #: CLI command invocations and option processing.
    CLI_INVOCATIONS = 'cli-invocations'

    #: Command execution events (start, finish, errors).
    COMMAND_EVENTS = 'command-events'

    #: Decisions made during the context ``adjust`` rule evaluation.
    ADJUST_DECISIONS = 'adjust-decisions'

    #: reStructuredText parsing and rendering for help output.
    HELP_RENDERING = 'help-rendering'

    #: Policy rule evaluation and application.
    POLICY = 'policy'

    @classmethod
    def from_spec(cls, spec: str) -> 'Topic':
        try:
            return cls(spec)

        except ValueError as error:
            import tmt.utils

            raise tmt.utils.GeneralError(
                f'Logging topic "{spec}" is invalid.'
                f" Possible choices are {', '.join(topic.value for topic in cls)}"
            ) from error


DEFAULT_TOPICS: set[Topic] = set()


LABEL_FORMAT = '[{label}]'


SingleLoggableValue = Union[
    str,
    dict[str, Any],
    int,
    bool,
    float,
    'tmt.utils.environment.Environment',
    'tmt.utils.FmfContext',
    'tmt.utils.Path',
    'tmt.utils.Command',
    'tmt.utils.ShellScript',
]
LoggableValue = Union[SingleLoggableValue, list[SingleLoggableValue]]


# TODO: this is an ugly hack, removing colors after they have been added...
# Wouldn't it be better to not add them at first place?
#
# This is needed to deal with the code that colorizes just part of the message, like
# tmt.result.Result outcomes: these are colorized, then merged with the number
# of such outcomes, for example, and the string is handed over to logging method.
# When colors are *not* to be applied, it's too late because colors have been
# applied already. Something to fix...
def _dont_decolorize(s: str) -> str:
    return s


def create_decolorizer(apply_colors: bool) -> Callable[[str], str]:
    if apply_colors:
        return _dont_decolorize

    import tmt.utils

    return tmt.utils.remove_color


def _debug_level_from_global_envvar() -> Optional[DebugLevel]:
    import tmt.utils

    raw_value = tmt.utils.Environment.from_environ().get('TMT_DEBUG', None)

    if raw_value is None:
        return 0

    return normalize_debug_level(raw_value)


def _verbosity_level_from_global_envvar() -> Optional[VerbosityLevel]:
    import tmt.utils

    raw_value = tmt.utils.Environment.from_environ().get('TMT_VERBOSE', None)

    if raw_value is None:
        return 0

    return normalize_verbosity_level(raw_value)


def _topics_from_global_envvar() -> set['Topic']:
    import tmt.utils

    raw_value = tmt.utils.Environment.from_environ().get('TMT_LOG_TOPIC', None)

    if raw_value is None:
        return set()

    topics: set[Topic] = set()

    for topic_spec in raw_value.strip().split():
        topics.add(Topic.from_spec(topic_spec))

    return topics


def decide_colorization(no_color: bool, force_color: bool) -> tuple[bool, bool]:
    """
    Decide whether the output and logging should be colorized.

    Based on values of CLI options, environment variables and output stream
    properties, a colorization setup is decided. The following inputs are
    evaluated, in this order:

    * if either of the ``--no-color`` CLI option, ``NO_COLOR`` or
        ``TMT_NO_COLOR`` environment variables are set, colorization would be
        disabled.
    * if either of the ``--force-color`` CLI option or ``TMT_FORCE_COLOR``
        environment variable are set, colorization would be forcefully
        enabled.

    If none of the situations above happened, colorization would be enabled for
    output and logging based on their respective stream TTY status. Output is
    sent to standard output, logging then to standard error output,
    colorization would then be the outcome of stream's :py:meth:`file.isatty`
    method.

    .. note::

       Be aware that "forced enable" is stronger than "forced disable". If
       ``--force-color`` or ``TMT_FORCE_COLOR`` are set, colors will be enabled
       despite any disabling options or environment variables.

    .. note::

       All inputs with the exception of ``isatty`` result control both types of
       output, regular output and logging, and applies to both of them. Only
       ``isatty`` outcome is specific for each type, and may result in one
       output type dropping colors while the other would be colorized.

    :param no_color: value of the ``--no-color`` CLI option.
    :param force_color: value of the `--force-color`` CLI option.
    :returns: a tuple of two booleans, one for output colorization, the other
        for logging colorization.
    """

    from tmt.utils import Environment

    environment = Environment.from_environ()

    # Default values: assume colors & unicorns everywhere.
    apply_colors_output = apply_colors_logging = True

    # Enforce colors if `--force-color` was used, or `TMT_FORCE_COLOR` envvar is set.
    if force_color or 'TMT_FORCE_COLOR' in environment:
        apply_colors_output = apply_colors_logging = True

    # Disable coloring if `--no-color` was used, or `NO_COLOR` or `TMT_NO_COLOR` envvar is set.
    elif no_color or 'NO_COLOR' in environment or 'TMT_NO_COLOR' in environment:
        apply_colors_output = apply_colors_logging = False

    # Autodetection, disable colors when not talking to a terminal.
    else:
        apply_colors_output = sys.stdout.isatty()
        apply_colors_logging = sys.stderr.isatty()

    return apply_colors_output, apply_colors_logging


def render_labels(labels: list[str]) -> str:
    if not labels:
        return ''

    from tmt.utils.themes import style

    return ''.join(
        # TODO: color here is questionable - it will be removed, but I'd rather not
        # add it at first place, and it should be configurable.
        style(LABEL_FORMAT.format(label=label), fg='cyan')
        for label in labels
    )


def indent(
    key: str,
    value: Optional[LoggableValue] = None,
    color: 'tmt.utils.themes.Style' = None,
    level: int = 0,
    labels: Optional[list[str]] = None,
    labels_padding: int = 0,
) -> str:
    """
    Indent a key/value message.

    If both ``key`` and ``value`` are specified, ``{key}: {value}``
    message is rendered. Otherwise, just ``key`` is used alone. If
    ``value`` contains multiple lines, each but the very first line is
    indented by one extra level.

    :param value: optional value to print at right side of ``key``.
    :param color: optional color to apply on ``key``.
    :param level: number of indentation levels. Each level is indented
                  by :py:data:`INDENT` spaces.
    :param labels: optional list of strings to prepend to each message.
        Each item would be wrapped within square brackets (``[foo] message...``).
    :param labels_padding: if set, rendered labels would be padded to this
        length.
    """

    from tmt.utils.themes import style

    indent = ' ' * INDENT * level

    # Colorize
    key = style(key, style=color)

    # Prepare prefix if labels provided
    prefix = render_labels(labels).ljust(labels_padding) + ' ' if labels else ''

    # Handle key only
    if value is None:
        return f'{prefix}{indent}{key}'

    # Key + non-string values
    if not isinstance(value, str):
        from tmt.utils import format_value

        value = format_value(value, wrap=False)

    # If there's just a single line (or less...), emit just that line,
    # with prefix and indentation, of course.
    lines = value.splitlines()
    if len(lines) <= 1:
        return f'{prefix}{indent}{key}: {value}'

    # If we have multiple lines to emit, a key is emitted on its own line,
    # and all lines of the value are emitted below the key, all with an
    # extra bit of indentation ("deeper").
    deeper = ' ' * INDENT

    return f'{prefix}{indent}{key}:\n' + '\n'.join(
        f'{prefix}{indent}{deeper}{line}' for line in lines
    )


def normalize_verbosity_level(raw_value: Any) -> Optional[VerbosityLevel]:
    def _raise(exc: Optional[Exception] = None) -> NoReturn:
        import tmt.utils

        message = (
            textwrap.dedent(
                f"""
            Verbosity level '{raw_value}' is invalid.
            Supported verbosity levels are
            {VERBOSITY_LEVELS[1]}
            (-{'v' * VERBOSITY_LEVELS[1]}
            or TMT_VERBOSE={VERBOSITY_LEVELS[1]})
            to
            {VERBOSITY_LEVELS[-1]}
            (-{'v' * VERBOSITY_LEVELS[-1]}
            or TMT_VERBOSE={VERBOSITY_LEVELS[-1]}).
            """
            )
            .replace('\n', ' ')
            .strip()
        )

        if exc is None:
            raise tmt.utils.GeneralError(message)

        raise tmt.utils.GeneralError(message) from exc

    # `None` is not necessarily expected, as all inputs should originate
    # in various CLI commands that accept the correct options, but it is
    # very hard to prove `verbose` is never `None` to type checkers. We
    # can remove this once we narrow this e.g. by passing verbosity to
    # `apply_verbosity_options` as a keyword parameter.
    if raw_value is None:
        return None

    if isinstance(raw_value, str):
        try:
            raw_value = int(raw_value)

        except ValueError as exc:
            _raise(exc=exc)

    if isinstance(raw_value, int) and raw_value in VERBOSITY_LEVELS:
        return cast(VerbosityLevel, raw_value)

    return _raise()


def normalize_debug_level(raw_value: Any) -> Optional[DebugLevel]:
    def _raise(exc: Optional[Exception] = None) -> NoReturn:
        import tmt.utils

        message = (
            textwrap.dedent(
                f"""
            Debug level '{raw_value}' is invalid. Supported debug levels are
            {DEBUG_LEVELS[1]} (-{'d' * DEBUG_LEVELS[1]} or TMT_DEBUG={DEBUG_LEVELS[1]})
            to
            {DEBUG_LEVELS[-1]} (-{'d' * DEBUG_LEVELS[-1]} or TMT_DEBUG={DEBUG_LEVELS[-1]}).
            """
            )
            .replace('\n', ' ')
            .strip()
        )

        if exc is None:
            raise tmt.utils.GeneralError(message)

        raise tmt.utils.GeneralError(message) from exc

    # `None` is not necessarily expected, as all inputs should originate
    # in various CLI commands that accept the correct options, but it is
    # very hard to prove `debug` is never `None` to type checkers. We
    # can remove this once we narrow this e.g. by passing debug level to
    # `apply_verbosity_options` as a keyword parameter.
    if raw_value is None:
        return None

    if isinstance(raw_value, str):
        try:
            raw_value = int(raw_value)

        except ValueError as exc:
            _raise(exc)

    if isinstance(raw_value, int) and raw_value in DEBUG_LEVELS:
        return cast(DebugLevel, raw_value)

    return _raise()


@container
class LogRecordDetails:
    """
    tmt's log message components attached to log records
    """

    key: str
    value: Optional[LoggableValue] = None

    color: 'tmt.utils.themes.Style' = None
    shift: int = 0

    logger_labels: list[str] = simple_field(default_factory=list[str])
    logger_labels_padding: int = 0

    logger_verbosity_level: VerbosityLevel = 0
    message_verbosity_level: Optional[VerbosityLevel] = None

    logger_debug_level: DebugLevel = 0
    message_debug_level: Optional[DebugLevel] = None

    logger_quiet: bool = False
    ignore_quietness: bool = False

    logger_topics: set[Topic] = simple_field(default_factory=set[Topic])
    message_topic: Optional[Topic] = None

    #: The source related to the log message. This is different from the stacktrace
    #: which is automatically handled. This is meant to track sources such as those
    #: from fmf file
    source: Optional[str] = None
    #: The reason for triggering the log.
    reason: Optional[str] = None


class LogRecord(logging.LogRecord):
    """
    Custom log record class, aware of our log record details.

    This class is never used for constructing actual records, it serves
    as type guard for type checkers, and formalized the existence and
    type of the :py:attr:`details` attribute.
    """

    details: LogRecordDetails

    @override
    def getMessage(self) -> str:
        if is_our_log_record(self):
            return indent(
                self.details.key,
                value=self.details.value,
                # Always apply colors - message can be decolorized later.
                color=self.details.color,
                level=self.details.shift,
                labels=self.details.logger_labels,
                labels_padding=self.details.logger_labels_padding,
            )

        return super().getMessage()


# Ask all loggers to use our custom record class, with our custom method
# for message formatting. This should be safe even when used by loggers
# not owned by tmt, our `LogRecord` is sane, `details` are optional, and
# checked by our custom `getMessage()` method.
logging.setLogRecordFactory(LogRecord)


def is_our_log_record(record: logging.LogRecord) -> TypeGuard[LogRecord]:
    """
    Type guard for narrowing logging record type.

    Narrows a log record down to our custom :py:class:`LogRecord` type.

    Once narrowed, the type checker should correctly recognize
    :py:attr:`LogRecord.details` attribute and its type.
    """

    return hasattr(record, 'details')


class RunWarningsHandler(logging.FileHandler):
    def __init__(self, filepath: Path) -> None:
        # mode="a": We want to keep the old warnings.yaml if we are running a new run on top
        # delay=True: If we did not have any warnings then we do not create the file at all
        super().__init__(filepath, mode="a", delay=True)


class LogfileHandler(logging.FileHandler):
    #: Paths of all log files to which ``LogfileHandler`` was attached.
    emitting_to: list[Path] = []

    def __init__(self, filepath: 'tmt.utils.Path') -> None:
        super().__init__(filepath, mode='a')

        LogfileHandler.emitting_to.append(filepath)


# ignore[type-arg]: StreamHandler is a generic type, but such expression would be incompatible
# with older Python versions. Since it's not critical to mark the handler as "str only", we can
# ignore the issue for now.
class ConsoleHandler(logging.StreamHandler):  # type: ignore[type-arg]
    pass


class _Formatter(logging.Formatter):
    def __init__(
        self, fmt: Optional[str] = None, datefmt: str = '%H:%M:%S', apply_colors: bool = False
    ) -> None:
        super().__init__(fmt=fmt, datefmt=datefmt)

        self.apply_colors = apply_colors

        self._decolorize = create_decolorizer(apply_colors)

    @override
    def formatMessage(self, record: logging.LogRecord) -> str:
        if is_our_log_record(record):
            record.message = self._decolorize(
                indent(
                    record.details.key,
                    value=record.details.value,
                    # Always apply colors - message can be decolorized later.
                    color=record.details.color,
                    level=record.details.shift,
                    labels=record.details.logger_labels,
                    labels_padding=record.details.logger_labels_padding,
                )
            )

        return super().formatMessage(record)


class LogfileFormatter(_Formatter):
    def __init__(self) -> None:
        super().__init__(fmt='%(asctime)s %(message)s', apply_colors=False)


class ConsoleFormatter(_Formatter):
    def __init__(self, apply_colors: bool = True, show_timestamps: bool = False) -> None:
        super().__init__(
            fmt='%(asctime)s %(message)s' if show_timestamps else '%(message)s',
            apply_colors=apply_colors,
        )


_RawRunWarningEntry: TypeAlias = dict[str, Any]


@container
class RunWarningEntry(SpecBasedContainer[_RawRunWarningEntry, _RawRunWarningEntry]):
    msg: str
    logger: str
    trace: str
    source: Optional[str]
    reason: Optional[str]

    @classmethod
    def from_spec(cls, spec: _RawRunWarningEntry) -> Self:
        return cls(**spec)


class RunWarningsFormatter(_Formatter):
    #: Yaml handler for formatting the content.
    _yaml_handler: YAML

    def __init__(self) -> None:
        from tmt.utils import _yaml

        # We do not use roundtrip loader here because that would require rewriting
        # the whole content each time, but the streaming nature of the logger
        # assumes that we will be appending when ``emit()`` is called. Instead we
        # make use of the document is composed of direct list items so we can
        # simply append each item as a new list.
        self._yaml_handler = _yaml(yaml_type="safe")
        super().__init__(fmt='%(message)s', datefmt='%H:%M:%S')

    def format(self, record: logging.LogRecord) -> str:
        if is_our_log_record(record):
            # Tmt warning, we take the original raw value
            record_copy = copy.copy(record)
            record_copy.msg = record.details.value
            warning_msg = super().format(record_copy)

            source: Optional[str] = record.details.source
            reason: Optional[str] = record.details.reason

        else:
            # Not a tmt owned warning
            warning_msg = super().format(record)

            source = "(external)"
            reason = None

        # The yaml content to be appended is always a single list item so that
        # it can be appended with the previous content
        # TODO: make this in a better yaml with a schema
        yaml_content = [
            RunWarningEntry(
                msg=warning_msg,
                logger=record.name,
                trace=f"{record.pathname}#{record.lineno}: {record.funcName}()",
                source=source,
                reason=reason,
            ).to_minimal_spec(),
        ]
        # Format and dump the yaml content
        string_io = io.StringIO()
        self._yaml_handler.dump(yaml_content, string_io)
        return string_io.getvalue()


class VerbosityLevelFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if record.levelno != logging.INFO:
            return True

        if not is_our_log_record(record):
            return True

        if record.details.message_verbosity_level is None:
            return True

        if record.details.logger_verbosity_level >= record.details.message_verbosity_level:
            return True

        return False


class DebugLevelFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if record.levelno != logging.DEBUG:
            return True

        if not is_our_log_record(record):
            return True

        if record.details.message_debug_level is None:
            return True

        if record.details.logger_debug_level >= record.details.message_debug_level:
            return True

        return False


class QuietnessFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if record.levelno not in (logging.DEBUG, logging.INFO, logging.WARNING):
            return True

        if not is_our_log_record(record):
            return False

        if not record.details.logger_quiet:
            return True

        if record.details.ignore_quietness:
            return True

        return False


class TopicFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if record.levelno not in (logging.DEBUG, logging.INFO):
            return True

        if not is_our_log_record(record):
            return False

        if record.details.message_topic is None:
            return True

        if record.details.message_topic in record.details.logger_topics:
            return True

        return False


class RunWarningsFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if record.levelno == logging.WARNING:
            return True

        return False


class VerboseLoggingFunction(Protocol):
    def __call__(
        self,
        key: str,
        value: Optional[str] = None,
        *,
        color: 'tmt.utils.themes.Style' = None,
        shift: int = 0,
        level: VerbosityLevel = 1,
        topic: Optional[Topic] = None,
        stacklevel: int = 1,
    ) -> None:
        pass


class Print(Protocol):
    def __call__(
        self,
        text: Optional[str] = None,
        *,
        color: 'tmt.utils.themes.Style' = None,
        file: Optional[TextIO] = None,
        nl: bool = True,
    ) -> None:
        pass


class Logger:
    """
    A logging entry point, representing a certain level of verbosity and handlers.

    Provides actual logging methods plus methods for managing verbosity levels
    and handlers.
    """

    verbosity_level: VerbosityLevel
    debug_level: DebugLevel

    def __init__(
        self,
        actual_logger: logging.Logger,
        base_shift: int = 0,
        labels: Optional[list[str]] = None,
        labels_padding: int = 0,
        verbosity_level: VerbosityLevel = DEFAULT_VERBOSITY_LEVEL,
        debug_level: DebugLevel = DEFAULT_DEBUG_LEVEL,
        quiet: bool = False,
        topics: Optional[set[Topic]] = None,
        apply_colors_output: bool = True,
        apply_colors_logging: bool = True,
    ) -> None:
        """
        Create a ``Logger`` instance with given verbosity levels.

        :param actual_logger: a :py:class:`logging.Logger` instance, the raw logger
            to use for logging.
        :param base_shift: shift applied to all messages processed by this logger.
        :param labels_padding: if set, rendered labels would be padded to this
            length.
        :param verbosity_level: desired verbosity level, usually derived from ``-v``
            command-line option.
        :param debug_level: desired debugging level, usually derived from ``-d``
            command-line option.
        :param quiet: if set, all messages would be suppressed, with the exception of
            warnings (:py:meth:`warn`), errors (:py:meth:`fail`) and messages emitted
            with :py:meth:`print`.
        """

        self._logger = actual_logger

        self._base_shift = base_shift

        self._child_id_counter = itertools.count()

        self.labels = labels or []
        self.labels_padding = labels_padding

        self.verbosity_level = verbosity_level
        self.debug_level = debug_level
        self.quiet = quiet
        self.topics = topics or DEFAULT_TOPICS

        self.apply_colors_output = apply_colors_output
        self.apply_colors_logging = apply_colors_logging

        self._decolorize_output = create_decolorizer(apply_colors_output)

    def __getstate__(self) -> dict[str, Any]:
        """
        Helper function for pickling.
        """
        state = self.__dict__.copy()
        current_count = next(state["_child_id_counter"])
        state["_child_id_counter"] = current_count
        self._child_id_counter = itertools.count(current_count)
        return state

    def __setstate__(self, state: dict[str, Any]) -> None:
        """
        Helper function for pickling.
        """
        current_count: int = state["_child_id_counter"]
        state["_child_id_counter"] = itertools.count(current_count)
        self.__dict__.update(state)

    def __repr__(self) -> str:
        return (
            f'<Logger:'
            f' name={self._logger.name}'
            f' verbosity={self.verbosity_level}'
            f' debug={self.debug_level}'
            f' quiet={self.quiet}'
            f' topics={self.topics}'
            f' apply_colors_output={self.apply_colors_output}'
            f' apply_colors_logging={self.apply_colors_logging}'
            f'>'
        )

    @property
    def apply_colors_output(self) -> bool:
        return self._apply_colors_output

    @apply_colors_output.setter
    def apply_colors_output(self, value: bool) -> None:
        self._apply_colors_output = value

        self._decolorize_output = create_decolorizer(self._apply_colors_output)

    @property
    def labels_span(self) -> int:
        """
        Length of rendered labels
        """

        return len(render_labels(self.labels))

    @staticmethod
    def _normalize_logger(logger: logging.Logger) -> logging.Logger:
        """
        Reset properties of a given :py:class:`logging.Logger` instance
        """

        logger.propagate = True
        logger.level = logging.DEBUG

        logger.handlers = []

        return logger

    def clone(self) -> 'Logger':
        """
        Create a copy of this logger instance.

        All its settings are propagated to new instance. Settings are **not** shared,
        and may be freely modified after cloning without affecting the other logger.
        """

        return Logger(
            self._logger,
            base_shift=self._base_shift,
            labels=self.labels[:],
            labels_padding=self.labels_padding,
            verbosity_level=self.verbosity_level,
            debug_level=self.debug_level,
            quiet=self.quiet,
            topics=self.topics,
            apply_colors_output=self.apply_colors_output,
            apply_colors_logging=self.apply_colors_logging,
        )

    def descend(
        self,
        logger_name: Optional[str] = None,
        extra_shift: int = 1,
    ) -> 'Logger':
        """
        Create a copy of this logger instance, but with a new raw logger.

        New :py:class:`logging.Logger` instance is created from our raw logger, forming a
        parent/child relationship between them, and it's then wrapped with ``Logger`` instance.
        Settings of this logger are copied to new one, with the exception of ``base_shift``
        which is increased by one, effectively indenting all messages passing through new logger.

        :param logger_name: optional name for the underlying :py:class:`logging.Logger` instance.
            Useful for debugging. If not set, a generic one is created.
        :param extra_shift: by how many extra levels should messages be indented by new logger.
        """

        logger_name = logger_name or f'logger{next(self._child_id_counter)}'
        actual_logger = self._normalize_logger(self._logger.getChild(logger_name))

        return Logger(
            actual_logger,
            base_shift=self._base_shift + extra_shift,
            labels=self.labels[:],
            labels_padding=self.labels_padding,
            verbosity_level=self.verbosity_level,
            debug_level=self.debug_level,
            quiet=self.quiet,
            topics=self.topics,
            apply_colors_output=self.apply_colors_output,
            apply_colors_logging=self.apply_colors_logging,
        )

    def add_logfile_handler(self, filepath: 'tmt.utils.Path') -> None:
        """
        Attach a log file handler to this logger
        """

        handler = LogfileHandler(filepath)

        handler.setFormatter(LogfileFormatter())

        handler.addFilter(TopicFilter())

        self._logger.addHandler(handler)

    def add_runwarnings_handler(self, filepath: Path) -> None:
        handler = RunWarningsHandler(filepath)

        handler.setFormatter(RunWarningsFormatter())

        handler.addFilter(RunWarningsFilter())

        self._logger.addHandler(handler)

    def add_console_handler(self, show_timestamps: bool = False) -> None:
        """
        Attach console handler to this logger.

        :param show_timestamps: when set, emitted messages would include
            the time.
        """

        handler = ConsoleHandler(stream=sys.stderr)

        handler.setFormatter(
            ConsoleFormatter(
                apply_colors=self.apply_colors_logging, show_timestamps=show_timestamps
            )
        )

        handler.addFilter(VerbosityLevelFilter())
        handler.addFilter(DebugLevelFilter())
        handler.addFilter(QuietnessFilter())
        handler.addFilter(TopicFilter())

        self._logger.addHandler(handler)

    def apply_verbosity_options(
        self,
        cli_invocation: Optional['tmt.cli.CliInvocation'] = None,
        **kwargs: Any,
    ) -> 'Logger':
        """
        Update logger's settings to match given CLI options.

        Use this method to update logger's settings after :py:meth:`Logger.descend` call,
        to reflect options given to a tmt subcommand.
        """

        actual_kwargs: dict[str, Any] = {}

        if cli_invocation is not None:
            actual_kwargs = cli_invocation.options

        actual_kwargs.update(kwargs)

        verbosity_level_from_global_envvar = _verbosity_level_from_global_envvar()

        if (
            verbosity_level_from_global_envvar is not None
            and verbosity_level_from_global_envvar != 0
        ):
            self.verbosity_level = verbosity_level_from_global_envvar

        else:
            verbosity_level = normalize_verbosity_level(actual_kwargs.get('verbose', None))

            if verbosity_level is None or verbosity_level == 0:
                pass

            else:
                self.verbosity_level = verbosity_level

        debug_level_from_global_envvar = _debug_level_from_global_envvar()

        if debug_level_from_global_envvar is not None and debug_level_from_global_envvar != 0:
            self.debug_level = debug_level_from_global_envvar

        else:
            debug_level_from_option = normalize_debug_level(actual_kwargs.get('debug', None))

            if debug_level_from_option is None or debug_level_from_option == 0:
                pass

            else:
                self.debug_level = debug_level_from_option

        quietness_level = actual_kwargs.get('quiet', False)

        if quietness_level is True:
            self.quiet = quietness_level

        topics_from_global_envvar = _topics_from_global_envvar()

        if topics_from_global_envvar:
            self.topics = topics_from_global_envvar

        else:
            topic_specs = actual_kwargs.get('log_topic', [])

            for topic_spec in topic_specs:
                self.topics.add(Topic.from_spec(topic_spec))

        return self

    @classmethod
    def create(
        cls,
        actual_logger: Optional[logging.Logger] = None,
        apply_colors_output: bool = True,
        apply_colors_logging: bool = True,
        **verbosity_options: Any,
    ) -> 'Logger':
        """
        Create a (root) tmt logger.

        This method has a very limited set of use cases:

        * CLI bootstrapping right after tmt started.
        * Unit tests of code that requires logger as one of its inputs.
        * 3rd party apps treating tmt as a library, i.e. when they wish tmt to
          use their logger instead of tmt's default one.

        :param actual_logger: a :py:class:`logging.Logger` instance to wrap.
            If not set, a default logger named ``tmt`` is created.
        """

        actual_logger = actual_logger or cls._normalize_logger(logging.getLogger('tmt'))

        return Logger(
            actual_logger,
            apply_colors_output=apply_colors_output,
            apply_colors_logging=apply_colors_logging,
        ).apply_verbosity_options(**verbosity_options)

    def _log(
        self,
        level: int,
        details: LogRecordDetails,
        message: str = '',
        stacklevel: int = 1,
    ) -> None:
        """
        Emit a log record describing the message and related properties.

        This method converts tmt's specific logging approach, with keys, values, colors
        and shifts, to :py:class:`logging.LogRecord` instances compatible with :py:mod:`logging`
        workflow and carrying extra information for our custom filters and handlers.
        """

        details.logger_labels = self.labels
        details.logger_labels_padding = self.labels_padding

        details.logger_verbosity_level = self.verbosity_level
        details.logger_debug_level = self.debug_level
        details.logger_quiet = self.quiet
        details.logger_topics = self.topics

        details.shift = details.shift + self._base_shift

        # stacklevel: This function is never called directly, instead it is called by one level
        # higher e.g. `info`. So we escape at least 2 levels of the stack (this function, and its
        # caller) + the requested stacklevel of the caller (default is the current caller of
        # `info`)
        self._logger._log(
            level,
            # No message - our log record class will utilize `details` instead.
            None,
            (),
            extra={'details': details},
            stacklevel=stacklevel + 2,
        )

    def print_format(
        self,
        text: str,
        *,
        color: 'tmt.utils.themes.Style' = None,
    ) -> str:
        """
        Format the given text in a way suitable for :py:meth:`print`
        """

        text = indent(
            text,
            # Always apply colors - message can be decolorized later.
            color=color,
            level=0,
            labels=self.labels,
            labels_padding=self.labels_padding,
        )

        return self._decolorize_output(text)

    def print(
        self,
        text: Optional[str] = None,
        *,
        color: 'tmt.utils.themes.Style' = None,
        file: Optional[TextIO] = None,
        nl: bool = True,
    ) -> None:
        text = text or ''
        file = file or sys.stdout
        end = '\n' if nl else ''

        print(self.print_format(text, color=color), file=file, end=end)

    def info(
        self,
        key: str,
        value: Optional[LoggableValue] = None,
        *,
        color: 'tmt.utils.themes.Style' = None,
        shift: int = 0,
        level: VerbosityLevel = 0,
        topic: Optional[Topic] = None,
        stacklevel: int = 1,
    ) -> None:
        self._log(
            logging.INFO,
            LogRecordDetails(
                key=key,
                value=value,
                color=color,
                shift=shift,
                message_verbosity_level=level,
                message_topic=topic,
            ),
            stacklevel=stacklevel,
        )

    @deprecated("Use Logger.info with the 'level' argument")
    def verbose(
        self,
        key: str,
        value: Optional[LoggableValue] = None,
        *,
        color: 'tmt.utils.themes.Style' = None,
        shift: int = 0,
        level: VerbosityLevel = 1,
        topic: Optional[Topic] = None,
        stacklevel: int = 1,
    ) -> None:
        self.info(
            key,
            value=value,
            color=color,
            shift=shift,
            level=level,
            topic=topic,
            stacklevel=stacklevel + 1,
        )

    def debug(
        self,
        key: str,
        value: Optional[LoggableValue] = None,
        *,
        color: 'tmt.utils.themes.Style' = None,
        shift: int = 0,
        level: DebugLevel = 1,
        topic: Optional[Topic] = None,
        stacklevel: int = 1,
    ) -> None:
        self._log(
            logging.DEBUG,
            LogRecordDetails(
                key=key,
                value=value,
                color=color,
                shift=shift,
                message_debug_level=level,
                message_topic=topic,
            ),
            stacklevel=stacklevel,
        )

    def warning(
        self,
        message: str,
        *,
        shift: int = 0,
        stacklevel: int = 1,
        source: Optional[str] = None,
        reason: Optional[str] = None,
    ) -> None:
        self._log(
            logging.WARNING,
            LogRecordDetails(
                key='warn',
                value=message,
                color='yellow',
                shift=shift,
                source=source,
                reason=reason,
            ),
            stacklevel=stacklevel,
        )

    @deprecated("Use Logger.warning instead")
    def warn(
        self,
        message: str,
        *,
        shift: int,
        stacklevel: int = 1,
    ) -> None:
        return self.warning(message, shift=shift, stacklevel=stacklevel + 1)

    def fail(
        self,
        message: str,
        *,
        shift: int = 0,
        stacklevel: int = 1,
    ) -> None:
        self._log(
            logging.ERROR,
            LogRecordDetails(key='fail', value=message, color='red', shift=shift),
            stacklevel=stacklevel,
        )

    _bootstrap_logger: Optional['Logger'] = None

    @classmethod
    def get_bootstrap_logger(cls) -> 'Logger':
        """
        Create a logger designed for tmt startup time.

        .. warning::

            This logger has a **very** limited use case span, i.e.
            before tmt can digest its command-line options and create a
            proper logger. This happens inside
            :py:func:`tmt.cli._root.main` function, but there are some
            actions taken by tmt code before this function is called by
            Click, actions that need to emit logging messages. Using it
            anywhere outside of this brief time in tmt's runtime should
            be ruled out.
        """

        if cls._bootstrap_logger is None:
            # Stay away of our future main logger
            actual_logger = Logger._normalize_logger(logging.getLogger('_tmt_bootstrap'))

            cls._bootstrap_logger = Logger.create(actual_logger=actual_logger)
            cls._bootstrap_logger.add_console_handler()

        return cls._bootstrap_logger
