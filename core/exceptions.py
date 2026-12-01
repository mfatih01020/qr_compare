# ==============================================================================
# QR COMPARE & AKILLI STOK SISTEMI - OZEL HATA HIERARSISI (EXCEPTIONS)
# except: pass yerine yapilandirilmis ve loglanabilir hata siniflari
# ==============================================================================
from typing import Optional, Dict, Any

class AppException(Exception):
    """Sistem genelindeki tum ozel istisnalarin temel sinifi."""
    status_code: int = 500
    error_code: str = "INTERNAL_ERROR"

    def __init__(self, message: str, status_code: int = None, error_code: str = None, details: dict = None):
        super().__init__(message)
        self.message = message
        if status_code is not None:
            self.status_code = status_code
        if error_code is not None:
            self.error_code = error_code
        self.details = details or {}

    def to_dict(self) -> dict:
        return {
            "success": False,
            "error": self.message,
            "error_code": self.error_code,
            "code": self.status_code,
            "details": self.details
        }

class ValidationError(AppException):
    status_code = 400
    error_code = "VALIDATION_ERROR"

    def __init__(self, message: str, errors: Optional[Dict[str, Any]] = None, details: Optional[Dict[str, Any]] = None, **kwargs):
        errs = errors if errors is not None else (details or {})
        super().__init__(message, status_code=400, error_code="VALIDATION_ERROR", details=errs)
        self.errors = errs

class SecurityError(AppException):
    status_code = 403
    error_code = "SECURITY_VIOLATION"

class AuthenticationError(AppException):
    status_code = 401
    error_code = "AUTHENTICATION_REQUIRED"

class AuthorizationError(AppException):
    status_code = 403
    error_code = "PERMISSION_DENIED"

class NotFoundError(AppException):
    status_code = 404
    error_code = "NOT_FOUND"

class DatabaseError(AppException):
    status_code = 500
    error_code = "DATABASE_ERROR"

class BKSTNetworkError(AppException):
    status_code = 502
    error_code = "BKST_NETWORK_UNREACHABLE"

class BKSTApiError(AppException):
    status_code = 502
    error_code = "BKST_API_REJECTED"

class SyncConflictError(AppException):
    status_code = 409
    error_code = "SYNC_CONFLICT"
