import logging
import logging.config

LOGGING_CONFIG = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "standard": {
            "format": "%(asctime)s - %(name)s - %(levelname)s - %(message)s",
            "datefmt": "%Y-%m-%d %H:%M:%S",
        },
    },
    "handlers": {
        "console": {
            "level": "INFO",
            "formatter": "standard",
            "class": "logging.StreamHandler",
            "stream": "ext://sys.stdout",  # Default is stderr
        },
    },
    "loggers": {
        "": {  # root logger
            "handlers": ["console"],
            "level": "INFO",
            "propagate": False,
        },
        "stream_viz": {  # Specific logger for the application
            "handlers": ["console"],
            "level": "INFO",  # Will be updated by setup_logging
            "propagate": False,
        },
        "uvicorn.error": {
            "level": "INFO",
            "handlers": ["console"],
            "propagate": False,
        },
        "uvicorn.access": {
            "handlers": ["console"],
            "level": "INFO",
            "propagate": False,
        },
    },
}


def setup_logging(debug_mode: bool = False):
    """Optionally configure logging level based on debug mode."""
    level = "DEBUG" if debug_mode else "INFO"
    # Ensure keys exist before assigning (ignore type errors for dict structure)
    if isinstance(LOGGING_CONFIG, dict) and "loggers" in LOGGING_CONFIG:
        loggers = LOGGING_CONFIG["loggers"]
        if isinstance(loggers, dict) and "stream_viz" in loggers:
            loggers["stream_viz"]["level"] = level

    if isinstance(LOGGING_CONFIG, dict) and "handlers" in LOGGING_CONFIG:
        handlers = LOGGING_CONFIG["handlers"]
        if isinstance(handlers, dict) and "console" in handlers:
            handlers["console"]["level"] = level
    # Optionally adjust root logger level too if needed
    # if "loggers" in LOGGING_CONFIG and "" in LOGGING_CONFIG["loggers"]:
    #     LOGGING_CONFIG["loggers"][""]["level"] = level # type: ignore
    logging.config.dictConfig(LOGGING_CONFIG)
