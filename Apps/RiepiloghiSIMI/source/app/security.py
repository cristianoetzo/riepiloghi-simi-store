"""Password, CSRF e limitazione dei tentativi di accesso."""
import base64
import hashlib
import hmac
import os
import secrets
import time
from collections import defaultdict

_N, _R, _P = 2 ** 14, 8, 1
MIN_PASSWORD = 10


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    h = hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P, dklen=32)
    return "scrypt${}${}${}${}${}".format(
        _N, _R, _P, base64.b64encode(salt).decode(), base64.b64encode(h).decode())


def verifica_password(password: str, memorizzato: str) -> bool:
    try:
        _, n, r, p, salt, h = memorizzato.split("$")
        calc = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt),
                              n=int(n), r=int(r), p=int(p), dklen=32)
        return hmac.compare_digest(calc, base64.b64decode(h))
    except Exception:
        return False


# hash fittizio: serve a spendere lo stesso tempo anche se l'utente non esiste
_FINTO = hash_password(secrets.token_urlsafe(16))


def verifica_finta(password: str) -> None:
    verifica_password(password, _FINTO)


def controlla_password_nuova(password: str) -> str | None:
    if len(password) < MIN_PASSWORD:
        return f"La password deve avere almeno {MIN_PASSWORD} caratteri."
    if password.isdigit() or password.isalpha():
        return "La password deve contenere sia lettere sia numeri o simboli."
    return None


def nuovo_token_csrf() -> str:
    return secrets.token_urlsafe(32)


def csrf_valido(atteso: str | None, ricevuto: str | None) -> bool:
    return bool(atteso) and bool(ricevuto) and hmac.compare_digest(atteso, ricevuto)


class LimiteTentativi:
    """Blocca temporaneamente dopo troppi accessi falliti (in memoria)."""

    def __init__(self, massimo: int = 5, finestra: int = 15 * 60):
        self.massimo, self.finestra = massimo, finestra
        self._falliti: dict[str, list[float]] = defaultdict(list)

    def _pulisci(self, chiave: str) -> list[float]:
        limite = time.time() - self.finestra
        self._falliti[chiave] = [t for t in self._falliti[chiave] if t > limite]
        return self._falliti[chiave]

    def bloccato(self, chiave: str) -> bool:
        return len(self._pulisci(chiave)) >= self.massimo

    def registra_fallimento(self, chiave: str) -> None:
        self._pulisci(chiave).append(time.time())

    def azzera(self, chiave: str) -> None:
        self._falliti.pop(chiave, None)
