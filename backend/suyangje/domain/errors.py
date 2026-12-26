"""Errors that are safe to show: fixed code, fixed message, never raw responses."""


class SuyangjeError(Exception):
    status = 400

    def __init__(self, error_code: str, message: str, details: list[str] | None = None):
        super().__init__(message)
        self.error_code = error_code
        self.message = message
        self.details = details or []


class PolicyRejected(SuyangjeError):
    status = 403


class NotFound(SuyangjeError):
    status = 404


class Conflict(SuyangjeError):
    status = 409


class ContractViolation(SuyangjeError):
    status = 422
