"""
Handle Plugins
"""

import functools
import importlib
import os
import pkgutil
import re
import sys
import textwrap
from collections.abc import Iterator
from importlib.metadata import entry_points
from types import ModuleType
from typing import (
    Any,
    Callable,
    Concatenate,
    Generic,
    Optional,
    ParamSpec,
    TypeVar,
    Union,
    cast,
    overload,
)

import tmt
import tmt.log
import tmt.utils
import tmt.utils.rest
from tmt.log import Logger
from tmt.utils import GeneralError, Path

P = ParamSpec('P')
ModuleT = TypeVar('ModuleT', bound=ModuleType)


# Two possibilities to load additional plugins:
# entry_points (setup_tools)
ENTRY_POINT_NAME = 'tmt.plugin'
# Directories with module in environment variable
ENVIRONMENT_NAME = 'TMT_PLUGINS'

# Make a note when plugins have been already explored
ALREADY_EXPLORED = False

_TMT_ROOT = Path(tmt.__file__).resolve().parent


def discover(path: Path) -> Iterator[str]:
    """
    Discover available plugins for given paths
    """

    for _, name, package in pkgutil.iter_modules([str(path)]):
        if not package:
            yield name


#
# Explore available sources, and load all plugins found. Possible sources are:
#
# * tmt's own packages (_explore_packages)
#    - tmt.steps.*
#    - tmt.export
#    - tmt.plugins
#
# * directories (_explore_directories)
#    - directories listed in TMT_PLUGINS envvar
#
# * packaging entry points (_explore_entry_points)
#    - tmt.plugin
#


# A list of tmt (sub)packages that may contain plugins. For each package, we
# track the package name and its path relative to tmt package sources.
#
# If you think of adding new package with plugins tmt should load on start,
# this is the place.
#
# TODO: this should be a list! Unfortunately, there is a circular import in play:
# tmt.steps import tmt.export, and tmt.export import tmt.steps.STEPS. Until that
# is resolved, to use `Exportable` in tmt.steps, we need a delayed import. Hence
# the function.
def _discover_packages() -> list[tuple[str, Path]]:
    from tmt.steps import STEPS

    return [(f'tmt.steps.{step}', Path('steps') / step) for step in STEPS] + [
        ('tmt.plugins', Path('plugins')),
        ('tmt.export', Path('export')),
        ('tmt.frameworks', Path('frameworks')),
        ('tmt.checks', Path('checks')),
        ('tmt.checks.internal', Path('checks/internal')),
        ('tmt.package_managers', Path('package_managers')),
        ('tmt.steps.prepare.feature', Path('steps/prepare/feature')),
        ('tmt.steps.prepare.artifact.providers', Path('steps/prepare/artifact/providers')),
        ('tmt.plugins.plan_shapers', Path('plugins/plan_shapers')),
    ]


def _explore_package(package: str, path: Path, logger: Logger) -> None:
    """
    Import plugins from a given Python package
    """

    logger.debug(f"Import plugins from the '{package}' package.", level=3)
    logger = logger.descend()

    for module in discover(path):
        import_module(module=f'{package}.{module}', logger=logger)


def _explore_directory(path: Path, logger: Logger) -> None:
    """
    Import plugins dropped into a directory
    """

    logger.debug(f"Import plugins from the '{path}' directory.", level=3)
    logger = logger.descend()

    _path = str(path)

    for module in discover(path):
        if _path not in sys.path:
            sys.path.insert(0, _path)

        import_module(module=module, path=path, logger=logger)


def _explore_custom_directories(logger: Logger) -> None:
    """
    Import plugins from directories listed in ``TMT_PLUGINS`` envvar
    """

    logger.debug('Import plugins from custom directories.', level=3)
    logger = logger.descend()

    environment = tmt.utils.Environment.from_environ()

    if not environment.get(ENVIRONMENT_NAME):
        logger.debug(
            f"No custom directories found in the '{ENVIRONMENT_NAME}' environment variable.",
            level=3,
        )
        return

    for _path in environment[ENVIRONMENT_NAME].split(os.pathsep):
        # TID251: `pathlib` does not provide `os.patch.expandvars`, its
        # use is allowed. For the simplicity, keeping `expanduser` as well,
        # to avoid str -> Path -> str -> Path conversion.
        _explore_directory(
            Path(os.path.expandvars(os.path.expanduser(_path))).resolve(),  # noqa: TID251
            logger,
        )


def _explore_entry_point(entry_point: str, logger: Logger) -> None:
    """
    Import all plugins hooked to an entry points
    """

    logger.debug(f"Import plugins from the '{entry_point}' entry point.", level=3)
    logger = logger.descend()

    try:
        entry_point_group = entry_points(group=entry_point)

        for found in entry_point_group:
            logger.debug(f"Loading plugin '{found.name}' ({found.value}).", level=3)
            found.load()

    except KeyError:
        logger.debug(f"No plugins detected for the '{entry_point}' entry point.", level=3)


def _explore_packages(logger: Logger) -> None:
    """
    Import all plugins bundled into tmt package
    """

    logger.debug('Import plugins from tmt packages.', level=3)

    for name, path in _discover_packages():
        _explore_package(name, _TMT_ROOT / path, logger.descend())


def _explore_directories(logger: Logger) -> None:
    """
    Import all plugins from various directories
    """

    logger.debug('Import plugins from custom directories.', level=3)

    _explore_custom_directories(logger.descend())


def _explore_entry_points(logger: Logger) -> None:
    """
    Import all plugins hooked to entry points
    """

    logger.debug('Import plugins from entry points.', level=3)

    _explore_entry_point(ENTRY_POINT_NAME, logger.descend())


def explore(logger: Logger, again: bool = False) -> None:
    """
    Explore all available plugin locations

    By default plugins are explored only once to save time. Repeated
    call does not have any effect. Use ``again=True`` to force plugin
    exploration even if it has been already completed before.
    """

    # Nothing to do if already explored
    global ALREADY_EXPLORED
    if ALREADY_EXPLORED and not again:
        return

    _explore_packages(logger)
    _explore_directories(logger)
    _explore_entry_points(logger)

    ALREADY_EXPLORED = True


# ignore[type-var,misc]: the actual type is provided by caller - the
# return value would be assigned a name, with a narrower module type.
# This type would be propagated into this type var.
def _import(
    *,
    module: str,
    logger: Logger,
) -> ModuleT:  # type: ignore[type-var,misc]
    """
    Import a module.

    :param module: name of a module to import. It may represent a
        submodule as well, using common dot notation (``foo.bar.baz``).
    :returns: imported module.
    :raises tmt.utils.GeneralError: when import fails.
    """

    if module in sys.modules:
        logger.debug(f"Module '{module}' already imported.", level=3)

        return cast(ModuleT, sys.modules[module])

    try:
        imported = cast(ModuleT, importlib.import_module(module))

    except ImportError as exc:
        raise tmt.utils.GeneralError(f"Failed to import the '{module}' module.") from exc

    if module not in sys.modules:
        raise tmt.utils.GeneralError(f"Module '{module}' imported but not accessible.")

    logger.debug(f"Successfully imported the '{module}' module.", level=3)

    return imported


# ignore[type-var,misc]: the actual type is provided by caller - the
# return value would be assigned a name, with a narrower module type.
# This type would be propagated into this type var.
def _import_or_raise(
    *,
    module: str,
    exc_class: type[BaseException],
    exc_message: Optional[str] = None,
    hint_id: Optional[str] = None,
    logger: Logger,
) -> ModuleT:  # type: ignore[type-var,misc]
    """
    Import a module, or raise an exception.

    :param module: name of a module to import. It may represent a submodule as well,
        using common dot notation (``foo.bar.baz``).
    :param exc_class: an exception class to raise on failure.
    :param exc_message: an exception message.
    :returns: imported module.
    """

    try:
        return _import(module=module, logger=logger)

    except tmt.utils.GeneralError as exc:
        if hint_id is not None:
            from tmt.utils.hints import print_hints

            print_hints(hint_id, logger=logger)

        if exc_message is not None:
            raise exc_class(exc_message) from exc

        raise exc_class(f"Failed to import the '{module}' module.") from exc


# ignore[type-var,misc]: the actual type is provided by caller - the
# return value would be assigned a name, with a narrower module type.
# This type would be propagated into this type var.
def import_module(
    *,
    module: str,
    path: Optional[Path] = None,
    logger: Logger,
) -> ModuleT:  # type: ignore[type-var,misc]
    """
    Import a module.

    :param module: name of a module to import. It may represent a
        submodule as well, using common dot notation (``foo.bar.baz``).
    :param path: if specified, it would be incorporated in exception
        message.
    :returns: imported module.
    :raises SystemExit: when import fails.
    """

    path = path or Path.cwd()

    return _import_or_raise(
        module=module,
        exc_class=GeneralError,
        exc_message=f"Failed to import the '{module}' module from '{path}'.",
        logger=logger,
    )


def import_member(
    *,
    module: str,
    member: str,
    logger: Logger,
) -> tuple[ModuleT, Any]:
    """
    Import member from given module, handle errors nicely
    """

    imported: ModuleT = import_module(module=module, logger=logger)

    # Get the member and return it
    if not hasattr(imported, member):
        raise tmt.utils.GeneralError(f"No such member '{member}' in module '{module}'.")

    return (imported, getattr(imported, member))


RegisterableT = TypeVar('RegisterableT')

#: A collection of known registries.
REGISTRIES: list['PluginRegistry[Any]'] = []


class PluginRegistry(Generic[RegisterableT]):
    """
    A container for plugins of shared purpose.

    A fancy wrapper for a dictionary at its core, but allows for nicer
    annotations and more visible semantics when working with plugins.

    For the basic use cases, the following should provide overview of
    the usage:

    .. code-block:: python

        # Create a new registry called `my plugins`, collecting plugins
        # of `MyPlugin` class:
        my_registry: PluginRegistry[type[MyPlugin]] = PluginRegistry('my plugins')

        # Create a decorator to mark classes as plugins belonging to the
        # new registry:
        my_plugin = my_registry.create_decorator()

        # Register a couple of plugins:
        @my_plugin('foo')
        class Foo(MyPlugin):
            ...

        @my_plugin('bar')
        class Bar(MyPlugin):
            ...

        # Work with plugins:
        my_registry.get_plugin('foo')  # Foo
        my_registry.get_plugin('baz')  # None

        my_registry.iter_plugin_ids()  # 'foo', 'bar', ...
        my_registry.iter_plugins()     # Foo, Bar, ...
        my_registry.items()            # ('foo', Foo), ('bar', Bar), ...
    """

    _plugins: dict[str, RegisterableT]

    def __init__(self, name: str) -> None:
        self.name = name

        self._plugins = {}

        global REGISTRIES
        REGISTRIES.append(self)

    def register_plugin(
        self,
        *,
        plugin_id: str,
        plugin: RegisterableT,
        raise_on_conflict: bool = True,
        logger: Logger,
    ) -> None:
        """
        Register a plugin with this registry.

        :param plugin_id: id of the plugin. Works as a label or name, and must
            may not be used in this registry yet.
        :param plugin: a plugin to register.
        :param raise_on_conflict: if set, an exception would be raised when
            id was already used.

            .. note::

               As of now, only a warning is logged, no exception is raised.
               Plugin discovery often happens in import time, and it is hard
               to manage it correctly without more changes in code.
        :param logger: used for logging.
        """

        if plugin_id in self._plugins and raise_on_conflict:
            # TODO: would be raising an exception better? Probably, but since
            # plugin discovery happens in import time, it's very hard to manage
            # it. For now, report a warning, but do not raise an exception yet.
            logger.warning(
                f"Registering plugin '{plugin}' collides"
                f" with an already registered id '{plugin_id}'"
                f" of plugin '{self._plugins[plugin_id]}'."
            )

            # raise tmt.utils.GeneralError(
            #     f"Registering plugin '{plugin.__module__}' collides"
            #     f" with an already registered id '{plugin_id}'"
            #     f" of plugin '{self._plugins[plugin_id]}'.")

        self._plugins[plugin_id] = plugin

        logger.debug(f"Registered plugin '{plugin}' with id '{plugin_id}'.", level=3)

    def get_plugin(self, plugin_id: str) -> Optional[RegisterableT]:
        """
        Find a plugin by its id.

        :returns: plugin or ``None`` if no such id has been registered.
        """

        return self._plugins.get(plugin_id, None)

    def iter_plugin_ids(self) -> Iterator[str]:
        yield from self._plugins.keys()

    def iter_plugins(self) -> Iterator[RegisterableT]:
        yield from self._plugins.values()

    def items(self) -> Iterator[tuple[str, RegisterableT]]:
        yield from self._plugins.items()

    def __len__(self) -> int:
        return len(self._plugins)

    def __bool__(self) -> bool:
        return bool(self._plugins)

    def create_decorator(
        self, on_register: Optional[Callable[Concatenate[str, RegisterableT, P], None]] = None
    ) -> Callable[Concatenate[str, P], Callable[[RegisterableT], RegisterableT]]:
        """
        Create a decorator that, applied to classes, registers them as plugins.

        :param on_register: if specified, it is called for every plugin
            being registered. It must accept plugin ID and plugin class,
            any additional positional and keyword arguments are made part
            of the decorator signature.
        :returns: a decorator registering the decorated class with the
            registry. The decorator must accept a single argument, the
            plugin ID, plus any additional positional and keyword arguments
            accepted by the ``on_register`` callback.
        """

        def _registerable_decorator(
            plugin_id: str, /, *args: P.args, **kwargs: P.kwargs
        ) -> Callable[[RegisterableT], RegisterableT]:
            def __registerable_decorator(cls: RegisterableT) -> RegisterableT:
                self.register_plugin(
                    plugin_id=plugin_id,
                    plugin=cls,
                    logger=Logger.get_bootstrap_logger(),
                )

                if on_register:
                    on_register(plugin_id, cls, *args, **kwargs)

                return cls

            return __registerable_decorator

        # ignore[return-value]: on paper, return value is not compatible
        # with the declaration, as `plugin_id` is a named argument. It is
        # the correct type, but having a name, it leads to `Arg(str, 'plugin_id')`
        # rather than `str` when mypy processes the annotations. And that's
        # not the same thing.
        return _registerable_decorator


class ModuleImporter(Generic[ModuleT]):
    """
    Import and return a module when called.

    A helper class for importing modules that cannot be imported in boot
    time. Constructs a callable that, when called, would import and
    return a given module. The module may be already imported, then it's
    taken from :py:attr:`sys.modules`.
    """

    def __init__(self, module: str, exc_class: type[Exception], hint_id: str) -> None:
        self._module_name = module
        self._exc_class = exc_class
        self._hint_id = hint_id

        self._module: Optional[ModuleT] = None

    def __call__(self, logger: Logger) -> ModuleT:
        if self._module is None:
            self._module = _import_or_raise(
                module=self._module_name,
                exc_class=self._exc_class,
                hint_id=self._hint_id,
                logger=logger,
            )

        assert self._module  # narrow type
        return self._module


# TODO: way too close to "plugin" concept - starting by making it
# separated from steps and reusable by other plugins that can be
# selected by ``--how``. Once cleared, we can get rid of it & maybe
# merge it into plugin classes as a trait/base class.


class Method(Generic[RegisterableT]):
    """
    Offers a selectable "method" of functionality - usually via ``how`` key/option.
    """

    name: str
    plugin_class: RegisterableT

    doc: str
    summary: str
    description: str

    def __init__(
        self,
        name: str,
        plugin_class: RegisterableT,
        doc: Optional[str] = None,
        installation_hint: Optional[str] = None,
    ) -> None:
        """
        :param name: name of the method, the value one can pass to the
            ``how`` key/option.
        :param plugin_class: the actual plugin class implementing the
            method.
        :param doc: if set, this is the method documentation to display.
            Otherwise, ``plugin_class`` docstring is used.
        :param installation_hint: if set, it would be included in the
            documentation to help user with the possibly missing
            requirements.
        :raises GeneralError: when the documentation is missing: ``doc``
            is unset and ``plugins_class`` lacks docstring.
        """

        doc = textwrap.dedent(doc or plugin_class.__doc__ or '').strip()

        if not doc:
            if plugin_class:
                raise tmt.utils.GeneralError(
                    f"Plugin class '{plugin_class}' provides no docstring."
                )

            raise tmt.utils.GeneralError(f"Plugin method '{name}' provides no docstring.")

        if installation_hint is not None:
            doc = (
                doc
                + '\n\n.. note::\n\n'
                + textwrap.indent(textwrap.dedent(installation_hint), '   ')
            )

        self.name = name
        self.plugin_class = plugin_class
        self.doc = (
            tmt.utils.rest.render_rst(doc, tmt.log.Logger.get_bootstrap_logger())
            if tmt.utils.rest.REST_RENDERING_ALLOWED
            else doc
        )

        # Parse summary and description from provided doc string
        lines = self.doc.splitlines()

        self.summary = lines[0].strip()
        self.description = '\n'.join(lines[1:]).strip()

    def __repr__(self) -> str:
        return f'<{self.name} from {self.plugin_class.__module__}>'

    @functools.cached_property
    def describe(self) -> str:
        """
        Format name and summary for a nice method overview.
        """

        return f'{self.name} '.ljust(22, '.') + f' {self.summary}'

    @functools.cached_property
    def usage(self) -> str:
        """
        Prepare a detailed usage from summary and description.
        """

        if self.description:
            usage: str = self.summary + '\n\n' + self.description

        else:
            usage = self.summary

        # Disable wrapping for all paragraphs
        return re.sub('\n\n', '\n\n\b\n', usage)


MethodT = TypeVar('MethodT', bound=Method[Any])


@overload
def provides_method(
    name: str,
    registration_callback: Callable[[str, RegisterableT, MethodT], None],
    method_class: type[MethodT],
    doc: Optional[str] = None,
    installation_hint: Optional[str] = None,
) -> Callable[[RegisterableT], RegisterableT]:
    pass


@overload
def provides_method(
    name: str,
    registration_callback: Callable[[str, RegisterableT, Method[RegisterableT]], None],
    method_class: None = None,
    doc: Optional[str] = None,
    installation_hint: Optional[str] = None,
) -> Callable[[RegisterableT], RegisterableT]:
    pass


def provides_method(
    name: str,
    registration_callback: Union[
        Callable[[str, RegisterableT, Method[RegisterableT]], None],
        Callable[[str, RegisterableT, MethodT], None],
    ],
    method_class: Optional[type[MethodT]] = None,
    doc: Optional[str] = None,
    installation_hint: Optional[str] = None,
) -> Callable[[RegisterableT], RegisterableT]:
    """
    A plugin class decorator to register plugin's method.

    In the following example, developer marks ``SomePlugin`` as providing
    two methods, ``foo`` and ``bar``, with ``bar`` being accompanied
    by a installation-time hint:

    .. code-block:: python

       @provides_method('foo')
       @provides_method('bar', installation_hint='baz')
       class SomePlugin(tmt.plugins.some.BasePlugin):
         ...

    :param name: name of the method, the value one can pass to the
        ``how`` key/option.
    :param registration_callback: invoked to perform the actual
        registration. Since the decorator is not aware of plugin
        registries or any other custom steps needed, this callback
        is responsible for registering the method. It is invoked with
        three arguments: method name, decorated class, and the method.
    :param doc: if set, this is the method documentation to display.
        Otherwise, ``plugin_class`` docstring is used.
    :param installation_hint: if set, it would be included in the
        documentation to help user with the possibly missing
        requirements.
    """

    def provides_method(cls: RegisterableT) -> RegisterableT:
        if method_class is not None:
            method: Method[Any] = method_class(
                name, cls, doc=doc, installation_hint=installation_hint
            )

        else:
            method = Method(name, cls, doc=doc, installation_hint=installation_hint)

        cast(Callable[[str, RegisterableT, Method[RegisterableT]], None], registration_callback)(
            name, cls, method
        )

        return cls

    return provides_method
