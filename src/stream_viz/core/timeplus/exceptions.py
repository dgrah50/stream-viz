class TimeplusHandlerError(Exception):
    """Base exception raised for errors related to Timeplus interaction."""

    pass


class TimeplusConnectionError(TimeplusHandlerError):
    """Exception raised for connection errors with Timeplus."""

    pass


class TimeplusQueryError(TimeplusHandlerError):
    """Exception raised for errors during Timeplus query execution."""

    pass
