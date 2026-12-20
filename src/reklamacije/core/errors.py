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


class NumberTaken(ConflictError):
    """Broj reklamacije unete na računaru prodavnice je na serveru već iskorišćen (ADR-045)."""


class AuthenticationError(DomainError):
    pass


class DeviceRevoked(AuthenticationError):
    """Računar nije (više) registrovan na serveru – pristup mu je opozvan (ADR-028, 7.5)."""


class SessionExpired(AuthenticationError):
    """Prijava na server je istekla, opozvana ili je nema – potrebna je nova prijava (ADR-028)."""


class NotSupported(ValidationError):
    """Server je stariji od programa i ne poznaje ovu radnju (ADR-040)."""


class UpdateRequired(DomainError):
    """Server ne prihvata ovu verziju programa – potrebna je nadogradnja programa (ADR-031)."""
