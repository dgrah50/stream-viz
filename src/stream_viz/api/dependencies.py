from stream_viz.core.perspective_manager import PerspectiveManager
from stream_viz.core.timeplus.streaming import TimeplusStreamingHandler


def get_timeplus_handler() -> TimeplusStreamingHandler | None:
    return TimeplusStreamingHandler.get_instance()


def get_perspective_manager() -> PerspectiveManager | None:
    return PerspectiveManager.get_instance()
