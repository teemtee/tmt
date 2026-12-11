from collections.abc import Sequence
from typing import Any, Callable, Optional

import click

import tmt.base
import tmt.base.core
import tmt.base.plan
import tmt.cli
import tmt.options
from tmt.cli._root import (
    _load_policies,
    plans,
    stories,
    tests,
)
from tmt.export import ExportableT, Exporter
from tmt.log import Logger
from tmt.options import (
    create_method_dispatcher_command,
    option,  # pyright: ignore[reportUnknownVariableType]
)
from tmt.policy import Policy
from tmt.utils import Path

_BASE_EXPORT_COMMAND_OPTIONS: Sequence[tmt.options.ClickOptionDecoratorType] = [
    *tmt.options.FILTERING_OPTIONS_LONG,
    option(
        '-n',
        '--dry',
        is_flag=True,
        help="Run in dry mode. No changes, please.",
    ),
    *tmt.options.VERBOSITY_OPTIONS,
]


def _export_fmf_ids(
    context: 'tmt.cli.Context',
    how: str,
    exporter: Exporter,
    load_objects: Callable[[], Sequence[tmt.base.Core]],
) -> None:
    context.obj.print(
        tmt.base.core.FmfId.export_collection(
            collection=[obj.fmf_id for obj in load_objects()],
            format=how,
            exporter=exporter,
            logger=context.obj.logger,
        )
    )


def _export_objects(
    context: 'tmt.cli.Context',
    how: str,
    object_class: type[ExportableT],
    exporter: Exporter,
    load_objects: Callable[[], list[ExportableT]],
    apply_policy: Optional[Callable[[Policy, list[ExportableT], Logger], None]] = None,
    policy_files: Sequence[Path] = (),
    policy_names: Sequence[str] = (),
    policy_root: Optional[Path] = None,
) -> None:

    objects = load_objects()

    if apply_policy is not None:
        policies = _load_policies(policy_names, policy_files, policy_root)

        for policy in policies:
            apply_policy(policy, objects, context.obj.logger)

    context.obj.print(
        object_class.export_collection(
            collection=objects, format=how, exporter=exporter, logger=context.obj.logger
        )
    )


def _create_export_command(
    exportable: type[ExportableT],
    extra_options: Optional[Sequence[tmt.options.ClickOptionDecoratorType]] = None,
) -> click.Command:
    from tmt.options import add_options_to_command

    extra_options = extra_options or []

    def on_invoke(
        context: 'tmt.cli.Context',
        how: str,
        policy_files: Sequence[Path] = (),
        policy_names: Sequence[str] = (),
        policy_root: Optional[Path] = None,
        fmf_id: bool = False,
        **kwargs: Any,
    ) -> None:
        if issubclass(exportable, tmt.base.Core):
            exportable.store_cli_invocation(context)

        if fmf_id:
            exporter = tmt.base.core.FmfId._get_exporter(
                format=how,
                invocation=tmt.cli.CliInvocation.from_context(context),
                logger=context.obj.logger,
            )

            # Yes, it's tests only, for historical reasons. It may change,
            # since plans and stories have fmf IDs too.
            _export_fmf_ids(context, how, exporter, context.obj.tree.tests)

            return

        exporter = exportable._get_exporter(
            format=how,
            invocation=tmt.cli.CliInvocation.from_context(context),
            logger=context.obj.logger,
        )

        if exportable is tmt.base.core.Test:
            _export_objects(
                context,
                how,
                exportable,
                exporter,
                # ignore[arg-type]: `ExportableT` and `Exportable` are
                # self-referencing, and mypy can't infer things correctly.
                context.obj.tree.tests,  # type: ignore[arg-type]
                lambda policy, objects, logger: policy.apply_to_tests(
                    # ignore[arg-type]: `Test` does not map easily to `ExportableT`,
                    # with the self-referencing. The code is correct, but
                    # type checker has hard time to prove it.
                    tests=objects,  # type: ignore[arg-type]
                    logger=logger,
                ),
                policy_files,
                policy_names,
                policy_root,
            )

        elif exportable is tmt.base.plan.Plan:
            _export_objects(
                context,
                how,
                exportable,
                exporter,
                # ignore[arg-type]: `ExportableT` and `Exportable` are
                # self-referencing, and mypy can't infer things correctly.
                context.obj.tree.plans,  # type: ignore[arg-type]
                lambda policy, objects, logger: policy.apply_to_plans(
                    # ignore[arg-type]: `Plan` does not map easily to `ExportableT`,
                    # with the self-referencing. The code is correct, but
                    # type checker has hard time to prove it.
                    plans=objects,  # type: ignore[arg-type]
                    logger=logger,
                ),
                policy_files,
                policy_names,
                policy_root,
            )

        elif exportable is tmt.base.core.Story:
            # Stories seem to have some special filtering.
            implemented: bool = kwargs['implemented']
            verified: bool = kwargs['verified']
            documented: bool = kwargs['documented']
            covered: bool = kwargs['covered']
            unimplemented: bool = kwargs['unimplemented']
            unverified: bool = kwargs['unverified']
            undocumented: bool = kwargs['undocumented']
            uncovered: bool = kwargs['uncovered']

            def _load_stories() -> list[tmt.base.core.Story]:
                return [
                    story
                    for story in context.obj.tree.stories(whole=True)
                    if story._match(
                        implemented,
                        verified,
                        documented,
                        covered,
                        unimplemented,
                        unverified,
                        undocumented,
                        uncovered,
                    )
                ]

            _export_objects(
                context,
                how,
                exportable,
                exporter,
                _load_stories,  # type: ignore[arg-type]
                # TODO: implement policy for stories, then we can turn
                # this into `lambda` & drop the `Optional` trait from
                # the signature.
                None,
                policy_files,
                policy_names,
                policy_root,
            )

    command = create_method_dispatcher_command(
        list(exportable._export_plugin_registry.iter_plugins()),
        'export',
        '',
        [*_BASE_EXPORT_COMMAND_OPTIONS, *extra_options],
        # ignore[arg-type]: the actual callable defines way more parameters,
        # the type allows `**kwargs` only. That's fine, but mypy cannot
        # verify that.
        on_invoke=on_invoke,  # type: ignore[arg-type]
        default_method=exportable._export_plugin_registry.get_plugin('yaml'),
        strict_choices=True,
    )

    return add_options_to_command(command, [])


tests.add_command(
    _create_export_command(
        tmt.base.core.Test,
        extra_options=[
            option(
                '--fmf-id',
                is_flag=True,
                help='Show fmf identifiers instead of test metadata.',
            ),
            *tmt.options.POLICY_OPTIONS,
        ],
    )
)
plans.add_command(
    _create_export_command(
        tmt.base.plan.Plan,
        extra_options=[
            *tmt.options.ENVIRONMENT_OPTIONS,
            *tmt.options.POLICY_OPTIONS,
        ],
    )
)
stories.add_command(
    _create_export_command(
        tmt.base.core.Story,
        extra_options=tmt.options.STORY_FLAGS_FILTER_OPTIONS,
    )
)
