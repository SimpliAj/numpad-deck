class ActionError(Exception):
    """An error the dashboard can translate: a stable code plus parameters."""

    def __init__(self, code, **params):
        super().__init__(code)
        self.code, self.params = code, params

    def to_dict(self):
        return {"code": self.code, **self.params}


def describe(exc):
    if isinstance(exc, ActionError):
        return exc.to_dict()
    return {"code": "raw", "message": str(exc) or type(exc).__name__}
