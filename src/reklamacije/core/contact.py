"""Telefon i e-mail na pravom mestu: ako je e-mail upisan u polje za telefon (ili telefon u polje za
e-mail), premešta se u svoje polje. Koristi se u ekranima (odmah po izlasku iz polja) i pri svakom
čuvanju podataka (i uvoz iz Excel-a, i rad preko servera)."""

from __future__ import annotations

_PHONE_CHARS = set("0123456789 +-/().")


def looks_like_email(value: str) -> bool:
    v = value.strip()
    return "@" in v and " " not in v


def looks_like_phone(value: str) -> bool:
    v = value.strip()
    return bool(v) and set(v) <= _PHONE_CHARS and sum(ch.isdigit() for ch in v) >= 6


def sort_contact(phone: str, email: str) -> tuple[str, str]:
    """(telefon, e-mail) posle premeštanja. Premešta se samo kada je mesto za drugu vrednost prazno
    ili su obe vrednosti zamenjene; ostalo ostaje kako je uneto."""
    mail_in_phone, phone_in_mail = looks_like_email(phone), looks_like_phone(email)
    if mail_in_phone and phone_in_mail:
        return email.strip(), phone.strip()
    if mail_in_phone and not email.strip():
        return "", phone.strip()
    if phone_in_mail and not phone.strip():
        return email.strip(), ""
    return phone, email
