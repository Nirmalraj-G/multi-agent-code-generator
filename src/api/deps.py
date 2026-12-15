"""The objects the routes depend on. Tests replace them with fakes."""

from dataclasses import dataclass

from sqlalchemy.orm import sessionmaker

from src.db.database import get_session_factory
from src.features.converter import ConversionPipeline
from src.workflow.graph import Pipeline, get_pipeline

_conversion: ConversionPipeline | None = None


def get_factory() -> sessionmaker:
    return get_session_factory()


def get_pipeline_dep() -> Pipeline:
    return get_pipeline()


def get_conversion_dep() -> ConversionPipeline:
    global _conversion
    if _conversion is None:
        _conversion = ConversionPipeline()
    return _conversion


@dataclass
class ToolKit:
    """Agents used by /explain, /review and /debug. None means: use the real one."""

    explainer: object | None = None
    reviewer: object | None = None
    debugger: object | None = None
    tester: object | None = None
    runner: object | None = None
    sandbox_check: object | None = None


def get_toolkit() -> ToolKit:
    return ToolKit()