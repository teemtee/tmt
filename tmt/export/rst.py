from typing import Optional

import tmt.base.core
import tmt.export
import tmt.export.template
from tmt.utils import Path


class RestructuredExportData(tmt.export.ExportPluginData):
    template: Optional[Path] = None
    include_title: bool = True


@tmt.base.core.Story.provides_export('rst')
class RestructuredExporter(tmt.export.ExportPlugin[RestructuredExportData]):
    """
    Export objects as Restructured Text documents.
    """

    _data_class = RestructuredExportData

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
