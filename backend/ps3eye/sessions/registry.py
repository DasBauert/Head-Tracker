"""All session kinds per variant. Register new tools here.

Key (variant, kind): both variants have e.g. a "track", but with their own
implementation."""

from .benchmark import BenchmarkSession
from .calibrate import CalibrationSession
from .collect_dataset import CollectDatasetSession
from .dual_track import DualTrackSession
from .head_geometry import HeadGeometrySession
from .preview import PreviewSession
from .single_calibrate import SingleCalibrationSession
from .single_track import SingleTrackSession

_ALL = (
    PreviewSession, DualTrackSession, CalibrationSession, HeadGeometrySession, BenchmarkSession,
    CollectDatasetSession, SingleTrackSession, SingleCalibrationSession,
)

SESSION_TYPES = {(variant, cls.kind): cls for cls in _ALL for variant in cls.variants}
