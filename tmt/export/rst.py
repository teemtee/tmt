from typing import Optional

import tmt.base.core
import tmt.container
import tmt.export
import tmt.export.template
from tmt.utils import Path


@tmt.container.container
class RestructuredExporterData(tmt.export.ExportPluginData):
    template: Optional[Path] = tmt.container.field(
        option='--template',
        default=None,
        metavar='PATH',
        help='Path to the template to render',
        normalize=tmt.utils.normalize_path,
    )

    include_title: bool = tmt.container.field(
        option='--include-title/--no-include-title',
        default=True,
        is_flag=True,
        help='Include object title in the rendered document.',
    )


@tmt.base.core.Story.provides_export('rst')
class RestructuredExporter(tmt.export.ExportPlugin[RestructuredExporterData]):
    """
    Export objects as Restructured Text documents.
    """

    _data_class = RestructuredExporterData

    def export_story(
        self,
        story: tmt.base.core.Story,
        keys: Optional[list[str]] = None,
    ) -> str:
        return tmt.export.template.TemplateExporter.render_template(
            template_filepath=self.data.template,
            default_template_filename='default-story.rst.j2',
            keys=keys,
            STORY=story,
            INCLUDE_TITLE=self.data.include_title,
        )

    def export_story_collection(
        self,
        stories: list[tmt.base.core.Story],
        keys: Optional[list[str]] = None,
    ) -> str:
        return '\n\n'.join([self.export_story(story, keys=keys) for story in stories])
