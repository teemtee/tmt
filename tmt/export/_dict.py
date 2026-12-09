import tmt.base.core
import tmt.base.plan
import tmt.export


@tmt.base.core.FmfId.provides_export('dict')
@tmt.base.core.Test.provides_export('dict')
@tmt.base.plan.Plan.provides_export('dict')
@tmt.base.core.Story.provides_export('dict')
class DictExporter(tmt.export.TrivialExporter[tmt.export.ExportPluginData]):
    """
    Export objects as Python-compatible mappings.
    """

    _data_class = tmt.export.ExportPluginData

    def _export(self, data: tmt.export._RawExported) -> str:
        return str(data)
