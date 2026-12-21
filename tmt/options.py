"""
Common options and the MethodCommand class
"""

import contextlib
import pathlib
import re
import textwrap
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any, Callable, Iterable, Optional, Protocol, Union

import click

import tmt.lint
import tmt.log
import tmt.utils
import tmt.utils.feeling_safe
from tmt.container import container
from tmt.plugins import Method

# When dealing with older Click packages (I'm looking at you, Python 3.6),
# we need to define FC on our own.
try:
    from click.decorators import FC

except ImportError:
    from typing import TypeVar

    FC = TypeVar('FC', bound=Union[Callable[..., Any], click.Command])  # type: ignore[misc]


if TYPE_CHECKING:
    import tmt.cli
    import tmt.utils


@container(frozen=True)
class Deprecated:
    """
    Version information and hint for obsolete options
    """

    since: str
    hint: Optional[str] = None

    @property
    def rendered(self) -> str:
        message = f"The option is deprecated since {self.since}"

        if self.hint:
            message = f'{message}, {self.hint}'

        return f'{message}.'


# Note: click 8.5.0 changed the generic typing of ParamType
# Also older python complain about import errors
class Path(click.ParamType):  # type: ignore[type-arg]
    name = 'path'

    def convert(  # noqa: RET503
        self,
        value: Any,
        param: Optional[click.Parameter],
        ctx: Optional[click.Context],
    ) -> Optional[tmt.utils.Path]:
        """
        Convert the value to the correct type. This is not called if
        the value is ``None`` (the missing value).

        This must accept string values from the command line, as well as
        values that are already the correct type. It may also convert
        other compatible types.

        The ``param`` and ``ctx`` arguments may be ``None`` in certain
        situations, such as when converting prompt input.

        If the value cannot be converted, call :py:meth:`fail` with a
        descriptive message.

        :param value: The value to convert.
        :param param: The parameter that is using this type to convert
            its value. May be ``None``.
        :param ctx: The current context that arrived at this value. May
            be ``None``.
        """

        if value is None:
            return None

        if isinstance(value, str):
            return tmt.utils.Path(value)

        if isinstance(value, tmt.utils.Path):
            return value

        if isinstance(value, pathlib.Path):  # noqa: TID251
            return tmt.utils.Path(str(value))

        if param is None:
            self.fail(
                f"A path-like string was expected, '{type(value).__name__}' found.",
                param=param,
                ctx=ctx,
            )

        self.fail(
            f"Field '{param.name}' must be a path-like string, '{type(value).__name__}' found.",
            param=param,
            ctx=ctx,
        )


# Originating in click.decorators, an opaque type describing "decorator" functions
# produced by click.option() calls: not options, but decorators, functions that attach
# options to a given command.
# Since click.decorators does not have a dedicated type for this purpose, we need
# to construct it on our own, but we can reuse a typevar click.decorators has.
_ClickOptionDecoratorType = Callable[[FC], FC]
# The type above is a generic type, `FC` being a typevar, so we have two options:
# * each place using the type would need to fill the variable, i.e. add [foo]`, or
# * we could do that right here, because right now, we don't care too much about
# what this `foo` type actually is - what's important is the identity, return type
# matches the type of the argument.
ClickOptionDecoratorType = _ClickOptionDecoratorType[Any]


def option(
    *param_decls: str,
    # Following parameters are inherited from click.option()/Option/Parameter.
    # May allow stricter types than the original, because tmt code base does not
    # care for every Click use case.
    show_default: bool = False,
    is_flag: bool = False,
    multiple: bool = False,
    count: bool = False,
    # Note: click 8.2.0 made Choice a generic, but on epel10 click 8.1.7 is used
    #  type-ignore the generic for now. This cascades into reportUnknownVariableType issues
    #  for pyright
    type: Optional[Union[click.Choice, Any]] = None,  # type: ignore[type-arg] # noqa: A002  `type` is shadowing a Python builtin
    help: Optional[str] = None,
    required: bool = False,
    default: Optional[Any] = None,
    nargs: Optional[int] = None,
    metavar: Optional[str] = None,
    prompt: Optional[str] = None,
    envvar: Optional[str] = None,
    hidden: bool = False,
    # Following parameters are our additions.
    choices: Optional[Sequence[str]] = None,
    deprecated: Optional[Deprecated] = None,
) -> ClickOptionDecoratorType:
    """
    Attaches an option to the command.

    This is a wrapper for :py:func:`click.option`, its parameters have the same
    meaning as those of ``click.option()``, and are passed to ``click.option()``,
    with the exception of ``deprecated`` parameter.

    :param choices: if set, it sets ``type`` of the option to
        :py:class:`click.Choices`, and limits option values to those
        listed in ``choices``.
    :param deprecated: if set, it is rendered and appended to ``help``. This
        parameter is **not** passed to :py:func:`click.option`.
    """

    if help:
        help = textwrap.dedent(help)

    # Add a deprecation warning for obsoleted options
    if deprecated:
        if help:
            help += ' ' + deprecated.rendered

        else:
            help = deprecated.rendered

    if choices is not None:
        type = click.Choice(choices)  # noqa: A001  `type` is shadowing a Python builtin

    # Add a metavar listing choices unless an explicit metavar has been provided
    if isinstance(type, click.Choice) and metavar is None:
        metavar = '|'.join(type.choices)  # pyright: ignore[reportUnknownArgumentType]

    # Instead of repeating all keyword parameters, use locals(), they are all there
    # already, and it's a dictionary - just don't forget to remove names that are
    # not accepted by click and the positional parameter.
    kwargs = locals().copy()
    kwargs.pop('param_decls')
    kwargs.pop('choices')
    kwargs.pop('deprecated')

    return click.option(*param_decls, **kwargs)


# Verbose, debug and quiet output
VERBOSITY_OPTIONS: list[ClickOptionDecoratorType] = [
    option(
        '-v',
        '--verbose',
        count=True,
        default=0,
        help="""
             Make the user-focused output more verbose. Can be used
             up to three times (``-v`` to ``-vvv``, or
             ``TMT_VERBOSE=1`` to ``TMT_VERBOSE=3``) for increasingly
             detailed output:

             * ``-v``/``TMT_VERBOSE=1``: Phase inputs and outputs are shown.
               The essential phase input and output such as discovered test
               names, required packages or individual test results.
             * ``-vv``/``TMT_VERBOSE=2``: Investigation details are shown.
               Details needed when investigating what went wrong such as log
               paths, remote links, external sources, guest facts, duration
               deadlines or executed commands.
             * ``-vvv``/``TMT_VERBOSE=3``: Full output. Command outputs,
               full test output, rendered script, other constructed input,
               queued/executed tasks.
             """,
    ),
    option(
        '-d',
        '--debug',
        count=True,
        default=0,
        help="""
             Make the developer-focused debugging output more verbose.
             Can be used up to three times (``-d`` to ``-ddd``, or
             ``TMT_DEBUG=1`` to ``TMT_DEBUG=3``) for increasingly
             detailed logging:

             * ``-d``/``TMT_DEBUG=1``: High-level info. Framework choice,
               policy application or reboot actions.
             * ``-dd``/``TMT_DEBUG=2``: Detailed operations. Actions
               such as step load, wake up, guest pull/push or playbook
               paths.
             * ``-ddd``/``TMT_DEBUG=3``: Internal plumbing. The
               low-level implementation details such as workdir handling,
               process termination, key normalization and similar.
             """,
    ),
    option(
        '-q',
        '--quiet',
        is_flag=True,
        help='Be quiet. Exit code is just enough for me.',
    ),
    option(
        '--log-topic',
        choices=[topic.value for topic in tmt.log.Topic],
        multiple=True,
        help="""
             If specified, --debug and --verbose would emit logs also
             for these topics. Can also be set via the ``TMT_LOG_TOPIC``
             environment variable using a space-separated list of topics
             (e.g. ``TMT_LOG_TOPIC="cli-invocations policy"``).
             """,
    ),
]

# Force, dry, feeling-safe and run again actions
DRY_OPTIONS: list[ClickOptionDecoratorType] = [
    option(
        '-n',
        '--dry',
        is_flag=True,
        default=False,
        help='Run in dry mode. No changes, please.',
    ),
]

FORCE_DRY_OPTIONS: list[ClickOptionDecoratorType] = [
    option(
        '-f',
        '--force',
        is_flag=True,
        help='Overwrite existing files and step data.',
    ),
    *DRY_OPTIONS,
]

AGAIN_OPTION: list[ClickOptionDecoratorType] = [
    option(
        '--again',
        is_flag=True,
        help='Run again, even if already done before.',
    ),
]

PLUGIN_SECURITY_OPTIONS: list[ClickOptionDecoratorType] = [
    option(
        '--exposable-runner-devices',
        metavar='PATTERN',
        envvar='TMT_EXPOSABLE_RUNNER_DEVICES',
        multiple=True,
        help="""
             Guests may require access to devices of the runner, and
             only devices whose path matches any of the regular
             expressions passed to this option would be made accessible.
             """,
    ),
]

SECURITY_OPTIONS: list[ClickOptionDecoratorType] = [
    option(
        '--feeling-safe',
        is_flag=True,
        default=None,
        envvar='TMT_FEELING_SAFE',
        help="""
             This option will enable potentially unsafe behavior such
             as executing tests directly on the test runner using the
             ``local`` provision method.

             This option is stronger than ``--allow-unsafe-behavior``,
             and it is processed first. ``tmt --feeling-safe`` will
             act the same as ``tmt --allow-unsafe-behavior=all``. Unlike
             ``--allow-unsafe-behavior``, this option does not support
             granular control, enables or disables every behavior at once.

             Use with caution, only when you can fully trust the ``tmt``
             metadata or if you know what you are doing.
             """,
    ),
    option(
        '--allow-unsafe-behavior',
        multiple=True,
        choices=tmt.utils.feeling_safe.unsafe_behavior_names(),
        envvar='TMT_ALLOW_UNSAFE_BEHAVIOR',
        help="""
             This option will enable potentially unsafe behavior such
             as executing tests directly on the test runner using the
             ``local`` provision method.

             This option is softer than ``--feeling-safe``, and it is
             processed after ``--feeling-safe``. Unlike ``--feeling-safe``,
             this option allows granular control over which unsafe behavior
             would be enabled.

             Use with caution, only when you can fully trust the ``tmt``
             metadata or if you know what you are doing.
             """,
    ),
    *PLUGIN_SECURITY_OPTIONS,
]

# TODO: Maybe this should be reversed.
IMPORT_BEFORE_NAME_FILTER_OPTION: list[ClickOptionDecoratorType] = [
    option(
        '--import-before-name-filter',
        envvar='TMT_IMPORT_BEFORE_NAME_FILTER',
        is_flag=True,
        default=False,
        help="""
             Import all external plans before applying filters. This
             is useful when you are using ``importing: become-parent``,
             where it would otherwise not apply the name filter correctly.
             Filtering by ``--filter`` and ``--condition`` are always applied
             after import and are not affected by this option.
             """,
    )
]

# Fix action
FIX_OPTIONS: list[ClickOptionDecoratorType] = [
    option('-F', '--fix', is_flag=True, help='Attempt to fix all discovered issues.')
]

WORKDIR_ROOT_OPTIONS: list[ClickOptionDecoratorType] = [
    option(
        '--workdir-root',
        metavar='PATH',
        envvar='TMT_WORKDIR_ROOT',
        default=tmt.utils.WORKDIR_ROOT,
        type=Path(),
        help=f"""
             Path to root directory containing run workdirs.
             Defaults to '{tmt.utils.WORKDIR_ROOT}'.
             """,
    )
]

FILTER_OPTION: list[ClickOptionDecoratorType] = [
    option(
        '-f',
        '--filter',
        'filters',
        metavar='FILTER',
        multiple=True,
        help="""
        Apply an advanced filter using key:value pairs and logical operators.
        For example 'tier:1 & tag:core'. Use the 'name' key to search by name.
        See 'pydoc fmf.filter' for detailed documentation on the syntax.
        """,
    ),
]

FILTER_OPTION_LONG: list[ClickOptionDecoratorType] = [
    option(
        '--filter',
        'filters',
        metavar='FILTER',
        multiple=True,
        help="""
        Apply an advanced filter using key:value pairs and logical operators.
        For example 'tier:1 & tag:core'. Use the 'name' key to search by name.
        See 'pydoc fmf.filter' for detailed documentation on the syntax.
        """,
    ),
]

FILTERING_OPTIONS: list[ClickOptionDecoratorType] = [
    click.argument('names', nargs=-1, metavar='[REGEXP|.]'),
    *FILTER_OPTION,
    option(
        '-c',
        '--condition',
        'conditions',
        metavar="EXPR",
        multiple=True,
        help="""
             Use arbitrary Python expression for filtering.

             This is an unsafe behavior, and requires either
             ``--allow-unsafe-behavior=cli.condition`` or ``--feeling-safe``.
             """,
    ),
    option(
        '--enabled',
        is_flag=True,
        help="Show only enabled tests, plans or stories.",
    ),
    option(
        '--disabled',
        is_flag=True,
        help="Show only disabled tests, plans or stories.",
    ),
    option(
        '--link',
        'links',
        metavar="RELATION:TARGET",
        multiple=True,
        help="""
             Filter by linked objects (regular expressions are supported for both relation and
             target).
             """,
    ),
    option(
        '-x',
        '--exclude',
        'exclude',
        metavar='[REGEXP]',
        multiple=True,
        help="Exclude a regular expression from search result.",
    ),
]


FILTERING_OPTIONS_LONG: list[ClickOptionDecoratorType] = [
    click.argument('names', nargs=-1, metavar='[REGEXP|.]'),
    *FILTER_OPTION_LONG,
    option(
        '--condition',
        'conditions',
        metavar="EXPR",
        multiple=True,
        help="""
             Use arbitrary Python expression for filtering.

             This is an unsafe behavior, and requires either
             ``--allow-unsafe-behavior=cli.condition`` or ``--feeling-safe``.
             """,
    ),
    option(
        '--enabled',
        is_flag=True,
        help="Show only enabled tests, plans or stories.",
    ),
    option(
        '--disabled',
        is_flag=True,
        help="Show only disabled tests, plans or stories.",
    ),
    option(
        '--link',
        'links',
        metavar="RELATION:TARGET",
        multiple=True,
        help="""
             Filter by linked objects (regular expressions are supported for both relation and
             target).
             """,
    ),
    option(
        '--exclude',
        'exclude',
        metavar='[REGEXP]',
        multiple=True,
        help="Exclude a regular expression from search result.",
    ),
]


STORY_FLAGS_FILTER_OPTIONS: list[ClickOptionDecoratorType] = [
    option(
        '--implemented',
        is_flag=True,
        help='Implemented stories only.',
    ),
    option(
        '--unimplemented',
        is_flag=True,
        help='Unimplemented stories only.',
    ),
    option(
        '--verified',
        is_flag=True,
        help='Stories verified by tests.',
    ),
    option(
        '--unverified',
        is_flag=True,
        help='Stories not verified by tests.',
    ),
    option(
        '--documented',
        is_flag=True,
        help='Documented stories only.',
    ),
    option(
        '--undocumented',
        is_flag=True,
        help='Undocumented stories only.',
    ),
    option(
        '--covered',
        is_flag=True,
        help='Covered stories only.',
    ),
    option(
        '--uncovered',
        is_flag=True,
        help='Uncovered stories only.',
    ),
]

FMF_SOURCE_OPTIONS: list[ClickOptionDecoratorType] = [
    option(
        '--source',
        is_flag=True,
        help="Select by fmf source file names instead of object names.",
    )
]

REMOTE_PLAN_OPTIONS: list[ClickOptionDecoratorType] = [
    option(
        '-s',
        '--shallow',
        is_flag=True,
        help='Do not clone remote plan.',
    )
]


_lint_outcomes = [member.value for member in tmt.lint.LinterOutcome.__members__.values()]

LINT_OPTIONS: list[ClickOptionDecoratorType] = [
    option(
        '--list-checks',
        is_flag=True,
        help='List all available checks.',
    ),
    option(
        '--enable-check',
        'enable_checks',
        metavar='CHECK-ID',
        multiple=True,
        type=str,
        help='Run only checks mentioned by this option.',
    ),
    option(
        '--disable-check',
        'disable_checks',
        metavar='CHECK-ID',
        multiple=True,
        type=str,
        help='Do not run checks mentioned by this option.',
    ),
    option(
        '--enforce-check',
        'enforce_checks',
        metavar='CHECK-ID',
        multiple=True,
        type=str,
        help='Consider linting as failed if any of the mentioned checks is not a pass.',
    ),
    option(
        '--failed-only',
        is_flag=True,
        help='Display only tests/plans/stories that fail a check.',
    ),
    option(
        '--outcome-only',
        multiple=True,
        choices=_lint_outcomes,
        help='Display only checks with the given outcome.',
    ),
]


ENVIRONMENT_OPTIONS: list[ClickOptionDecoratorType] = [
    option(
        '-e',
        '--environment',
        metavar='KEY=VALUE|@FILE',
        multiple=True,
        help="""
             Set environment variable. Can be specified multiple times. The "@" prefix marks a file
             to load (yaml or dotenv formats supported).
             """,
    ),
    option(
        '--environment-file',
        metavar='FILE|URL',
        multiple=True,
        help="""
             Set environment variables from file or url (yaml or dotenv formats are supported). Can
             be specified multiple times.
             """,
    ),
]

POLICY_OPTIONS: list[ClickOptionDecoratorType] = [
    option(
        '--policy-file',
        'policy_files',
        metavar='PATH',
        type=Path(),
        envvar='TMT_POLICY_FILE',
        multiple=True,
        help="""
             Location of a file with policy rules for modification of
             test metadata keys. Both absolute and relative paths are
             accepted; a relative path is interpreted either against the
             current working directory, or against the policy root
             directory if it was specified.
             """,
    ),
    option(
        '--policy-name',
        'policy_names',
        metavar='NAME',
        envvar='TMT_POLICY_NAME',
        multiple=True,
        help="""
             Name of the file with policy rules for modification of test
             metadata keys. The name would be extended with ``.yaml``
             suffix, and tmt will try to locate it under the policy root
             directory.
             """,
    ),
    option(
        '--policy-root',
        metavar='PATH',
        type=Path(),
        envvar='TMT_POLICY_ROOT',
        help="""
             If set, policy files must be located under this directory.
             Policy specified by its name is searched under this
             directory only, and policy specified by its filepath will
             be allowed only if the filepath is under this directory.
             """,
    ),
]

RECIPE_OPTIONS: list[ClickOptionDecoratorType] = [
    option(
        '--recipe',
        default=None,
        help='Path to the recipe file.',
        metavar='PATH',
        type=Path(),
    )
]


def add_options_to_command(command: FC, options: Iterable[ClickOptionDecoratorType]) -> FC:
    """
    Attach the given options to the given command.

    :param command: command to update.
    :param options: options to attach. They are applied in the order.
    :returns: the given command.
    """

    for option in options:
        command = option(command)

    return command


def create_options_decorator(options: list[ClickOptionDecoratorType]) -> Callable[[FC], FC]:
    def common_decorator(fn: FC) -> FC:
        return add_options_to_command(fn, reversed(options))

    return common_decorator


class OnInvokeCallback(Protocol):
    """
    A callback to invoke when the method dispatcher command runs.
    """

    def __call__(self, context: 'tmt.cli.Context', **kwargs: Any) -> None:
        pass


def create_method_dispatcher_class(
    method_map: dict[str, click.core.Command],
    likely_subcommands: Optional[Sequence[str]] = None,
    default_method: Optional[tuple[Method[Any], click.core.Command]] = None,
    consume_everything: bool = False,
) -> type[click.Command]:
    """
    Create special command to dispatch different commands based on an option.

    Based on the value of the ``--how`` option, a command is selected,
    and the follow-up command-line interaction happens against the
    selected command.

    :param method_map: a mapping between a value of the ``--how`` option,
        and a command it maps to.
    :param likely_subcommands: if set, unknown command line arguments
        would be checked against items of this collection. When found
        in the collection, the dispatcher would stop looking for matching
        method, assuming new subcommand begins on the command line.
    :param default_method: if set, it serves as the default value for
        the CLI option, and is used when no ``how`` is detected.
    :param consume_everything: if set, when reaching unexpected token,
        the search for ``--how`` option would continue. Otherwise, the
        command stops looking.
    :returns: command class that can invoke command based on the value
        of the ``--how`` option.
    """

    class HowableCommand(click.Command):
        _method: Optional[click.Command] = None

        def _check_method(self, context: 'tmt.cli.Context', args: list[str]) -> None:
            how: Optional[str] = None

            def _find_option_by_arg(arg: str) -> Optional[click.Parameter]:
                for option in self.params:
                    if arg in option.opts or arg in option.secondary_opts:
                        return option

                return None

            def _find_how(args: list[str]) -> Optional[str]:
                while args:
                    arg = args.pop(0)

                    # Handle '--how method' or '-h method'
                    if arg in ['--how', '-h']:
                        # Found `-h/--how foo`, next argument is how'
                        return args.pop(0)

                    # Handle '--how=method'
                    if arg.startswith('--how='):
                        return re.sub('^--how=', '', arg)

                    # Handle '-hmethod'
                    if arg.startswith('-h'):
                        return re.sub('^-h ?', '', arg)

                    # Handle anything that looks like an option
                    if arg.startswith('-'):
                        # Is it a --foo or --foo=bar?
                        match = re.match(r'(--[a-z\-]+)(=.*)?', arg)
                        if match:
                            if match.group(2):
                                # Found option like '--foo=bar'
                                continue
                        else:
                            # Or is it a -f?
                            match = re.match(r'(-[a-z])', arg)
                            if match is None:
                                # Found unexpected option format
                                return None
                        option_name: str = match.group(1)
                        option = _find_option_by_arg(option_name)
                        if option is None:
                            # Unknown option? Probably remain silent, Click should report it in.
                            return None

                        # Options, unlike arguments, may not consume any additional arguments
                        if isinstance(option, click.core.Option):
                            if option.is_flag:
                                # Found a flag
                                continue
                            if option.count:
                                # Found options like '-ddd'
                                continue

                        # Consume all remaining arguments. Think `ls /foo /bar ...`, it's not
                        # possible to tell which of these is an actual argument or misspelled
                        # subcommand name.
                        if option.nargs == -1:
                            # Found option consuming all arguments
                            return None
                        if option.nargs == 0:
                            # Found option with no arguments
                            continue

                        # Consume the given number of arguments
                        for _ in range(option.nargs):
                            args.pop(0)

                        continue

                    if likely_subcommands:
                        if any(subcommand.startswith(arg) for subcommand in likely_subcommands):
                            # Found a subcommand
                            return None

                        # We're left with a string that does not start with `-`, and which has not
                        # been claimed by an option. It is highly likely this is a misspelled
                        # subcommand name.
                        raise tmt.utils.SpecificationError(
                            f"Unable to parse command line, left with unexpected argument '{arg}'."
                        )

                    if not consume_everything:
                        return None

                return None

            with contextlib.suppress(IndexError):
                how = _find_how(args[:])

            # Find method with the first matching prefix
            if how is not None:
                for method_name, command in method_map.items():
                    if method_name.startswith(how):
                        self._method = command
                        break

            elif default_method is not None:
                how = default_method[0].name
                self._method = default_method[1]

            if how and self._method is None:
                from tmt.utils.hints import print_hints

                # Use run for logging, steps may not be initialized yet
                assert self.name is not None  # narrow type

                print_hints(f'{self.name}/{how}', ignore_missing=True, logger=context.obj.logger)
                print_hints(self.name, ignore_missing=True, logger=context.obj.logger)

                raise tmt.utils.SpecificationError(f"Unsupported {self.name} method '{how}'.")

        def parse_args(  # type: ignore[override]
            self, context: 'tmt.cli.Context', args: list[str]
        ) -> list[str]:
            self._check_method(context, args)

            if self._method is not None:
                return self._method.parse_args(context, args)

            return super().parse_args(context, args)

        def get_help(self, context: 'tmt.cli.Context') -> str:  # type: ignore[override]
            if self._method is not None:
                return self._method.get_help(context)

            return super().get_help(context)

        def invoke(self, context: 'tmt.cli.Context') -> Any:  # type: ignore[override]
            if self._method:
                return self._method.invoke(context)

            return super().invoke(context)

    return HowableCommand


# TODO: this could become a method of a custom `click.Command` class.
# See https://github.com/teemtee/tmt/issues/5380.
def _create_base_command(
    name: str,
    owner: str,
    usage: str,
    methods: Sequence[Method[Any]],
    options: Sequence[ClickOptionDecoratorType],
    command_class: Optional[type[click.Command]] = None,
    on_invoke: Optional[OnInvokeCallback] = None,
    default_method: Optional[Method[Any]] = None,
    strict_choices: bool = False,
) -> click.Command:
    """
    Create a base command for both method and dispatcher commands.

    :param name: name of the command.
    :param owner: label of the "owner" of the command - a step,
        individual plugin, etc. Used for nicer help messages.
    :param usage: the text to print out as command's "usage text", i.e.
        before listing options and their help.
    :param methods: methods to allow as ``--how`` values.
    :param options: options to attach to the created command.
    :param command_class: if set, use this class instead of the default
        one when constructing the command.
    :param on_invoke: if set, call this callable when command gets
        invoked.
    :param default_method: if set, it serves as the default value for
        the CLI option.
    :param strict_choices: if set, the values accepted by ``--how``
        would be constrained to the method names only. Otherwise, the
        restriction is left to the ``on_invoke`` & co.
    """

    # First, the actual command code.
    def command(context: 'tmt.cli.Context', **kwargs: Any) -> None:
        if on_invoke is not None:
            on_invoke(context, **kwargs)

    # Then apply the options by invoking them as if they were decorators.
    command = add_options_to_command(command, options)

    default = default_method.name if default_method else None
    # Cannot use `choices=...` by default, because we want to allow values
    # that are not on the list *as long as they are clearly matching values
    # on the list*. For example, `virtual` is absolutely acceptable as
    # long as some `virtual.*` plugin is available.
    #
    # TODO: see https://github.com/teemtee/tmt/issues/4575 for removal
    # of this feature.
    choices = [method.name for method in methods] if strict_choices else None

    # And then the rest, `@option(...)` for `--how`, context, and
    # finally `@click.command(...)`.
    command = option(
        '-h',
        '--how',
        metavar='|'.join(sorted(method.name for method in methods)),
        choices=choices,
        default=default,
        help=f'Use specified method for {owner}.',
    )(command)

    # ignore[arg-type]: `pass_context` annotations add `Context`
    # parameter, but we already have that one, because we use it
    # in the command code. This is probably much less visible when
    # `pass_context` is used as a decorator.
    command = click.pass_context(command)  # type: ignore[arg-type]

    return click.command(cls=command_class, help=usage, name=name)(command)


def plugin_environment_variable_name(owner: str, method_name: str, param_name: str) -> str:
    """
    Build the environment variable name for a plugin option.
    """

    return (
        f'TMT_PLUGIN_{owner.upper()}_{method_name.upper().replace("-", "_")}_{param_name.upper()}'
    )


def create_method_dispatcher_command(
    methods: Sequence[Method[Any]],
    owner: str,
    dispatcher_usage: str,
    base_options: Optional[Sequence[ClickOptionDecoratorType]] = None,
    allow_other_subcommands: bool = False,
    likely_subcommands: Optional[Sequence[str]] = None,
    on_invoke: Optional[OnInvokeCallback] = None,
    default_method: Optional[Method[Any]] = None,
    strict_choices: bool = False,
) -> click.Command:
    """
    Create a "dispatcher" command that invokes others based on ``--how`` option.

    A dispatcher command will inspect its ``-how`` option, and then
    it will try to find the "implementation method" selected by the
    option, which would be then invoked to handle the follow-up work.

    :param methods: methods the command can pick from.
    :param owner: label of the "owner" of the command - a step,
        individual plugin, etc. Used for nicer help messages, and as
        a name of the created command.
    :param dispatcher_usage: the text to print out as command's "usage
        text", i.e. before listing options and their help.
    :param likely_subcommands: if set, unknown command line arguments
        would be checked against items of this collection. When found
        in the collection, the dispatcher would stop looking for matching
        method, assuming new subcommand begins on the command line.
    :param on_invoke: if set, call this callable when command gets
        invoked.
    """

    base_options = base_options or []
    likely_subcommands = likely_subcommands or ()

    # Build one command for each of the methods.
    method_map: dict[str, click.Command] = {}
    default_method_entry: Optional[tuple[Method[Any], click.core.Command]] = None

    for method in methods:
        # Begin with the base command shared by plugins of this set.
        command = _create_base_command(
            method.name,
            owner,
            method.usage,
            methods,
            base_options,
            default_method=default_method,
            on_invoke=on_invoke,
            strict_choices=strict_choices,
        )

        # Then, add plugin-specific options.
        command = add_options_to_command(command, method.plugin_class.options(how=method.name))

        method_map[method.name] = command

        if default_method is not None and method.name == default_method.name:
            default_method_entry = (default_method, command)

        for param in command.params:
            if param.name == 'how':
                continue

            if not isinstance(param, click.Option):
                continue

            assert command.name is not None  # narrow type
            assert param.name is not None  # narrow type

            envvar = plugin_environment_variable_name(owner, method.name, param.name)

            # We do not want to overwrite existing envvar setup of the parameter,
            # we want to *add* our variable. The `envvar` attribute can be of
            # different types, carefully modify each variant:

            # Unset...
            if param.envvar is None:
                param.envvar = [envvar]

            # ..., a string, i.e. a single pre-set envvar, ...
            elif isinstance(param.envvar, str):
                param.envvar = [param.envvar, envvar]

            # ..., a list of strings, i.e. several pre-set envvars, or...
            elif isinstance(param.envvar, list):
                param.envvar.append(envvar)

            # ... or an unexpected type we don't know how to handle.
            else:
                raise tmt.utils.GeneralError(
                    f"Envvar property of '{param.name}' option "
                    f"set to unexpected type '{type(param.envvar)}'."
                )

    # Now when we have all commands, we can create the dispatcher command.
    dispatcher_command_class = create_method_dispatcher_class(
        method_map,
        likely_subcommands=likely_subcommands,
        default_method=default_method_entry,
        consume_everything=not allow_other_subcommands,
    )

    return _create_base_command(
        owner,
        owner,
        dispatcher_usage,
        methods,
        base_options,
        default_method=default_method,
        command_class=dispatcher_command_class,
        on_invoke=on_invoke,
        strict_choices=strict_choices,
    )
