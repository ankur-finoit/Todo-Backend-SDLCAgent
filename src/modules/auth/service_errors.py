"""Auth service error classes — separated for reuse and clarity."""  # REQ-001, REQ-002


class AuthServiceError(Exception):
    """Base error for auth service."""

    def __init__(self, message: str, code: str, status_code: int = 400):
        self.message = message
        self.code = code
        self.status_code = status_code
        super().__init__(message)


class DuplicateEmailError(AuthServiceError):
    def __init__(self) -> None:
        super().__init__(
            message="A user with this email already exists",
            code="DUPLICATE_EMAIL",
            status_code=409,
        )


class DuplicateUsernameError(AuthServiceError):
    def __init__(self) -> None:
        super().__init__(
            message="A user with this username already exists",
            code="DUPLICATE_USERNAME",
            status_code=409,
        )


class InvalidTokenError(AuthServiceError):
    def __init__(
        self, reason: str = "Invalid or expired confirmation token"
    ) -> None:
        super().__init__(
            message=reason,
            code="INVALID_TOKEN",
            status_code=400,
        )


class InvalidCredentialsError(AuthServiceError):
    """Raised when login credentials are invalid."""  # REQ-002

    def __init__(self) -> None:
        super().__init__(
            message="Invalid email or password",
            code="INVALID_CREDENTIALS",
            status_code=401,
        )


class AccountNotConfirmedError(AuthServiceError):
    """Raised when user email is not confirmed."""  # REQ-002

    def __init__(self) -> None:
        super().__init__(
            message="Email address has not been confirmed",
            code="EMAIL_NOT_CONFIRMED",
            status_code=401,
        )


class InvalidRefreshTokenError(AuthServiceError):
    """Raised when refresh token is invalid or expired."""  # REQ-002

    def __init__(
        self, reason: str = "Invalid or expired refresh token"
    ) -> None:
        super().__init__(
            message=reason,
            code="INVALID_REFRESH_TOKEN",
            status_code=401,
        )
