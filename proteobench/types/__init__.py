"""
Typed data contracts (pandera schemas) for the tables passed between pipeline steps.

Currently provides the schema for the standard format produced by
:meth:`proteobench.io.parsing.parse_settings.ParseSettingsQuant.convert_to_standard_format`.
"""

from proteobench.types.standard_format import (
    standard_format_schema,
    standard_format_schema_from_parser,
)

__all__ = ["standard_format_schema", "standard_format_schema_from_parser"]
