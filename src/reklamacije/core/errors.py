"""Greške poslovne logike. Poruke su na srpskom i namenjene korisniku."""

from __future__ import annotations


class DomainError(Exception):
    """Osnovna greška poslovne logike."""


class ValidationError(DomainError):
    pass


class PermissionDenied(DomainError):
    pass


class NotFound(DomainError):
    pass


class ConflictError(DomainError):
    pass


class AuthenticationError(DomainError):
    pass
