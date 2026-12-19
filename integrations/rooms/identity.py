"""Short-lived, self-signed TLS identities for room hosts.

On iOS and Android the platform's own P-256 key provider creates the key
(``CURoomIdentity`` from ``native/ios/RoomIdentity.swift`` and
``io.github.ispaure.commonutils.RoomIdentity`` from ``native/android``); this
module encodes and signs the certificate around it. Elsewhere, or when the native
class is not compiled into the app, the interpreter's own OpenSSL 3 creates the
whole identity. Guests pin the certificate hash, so the subject is informational.
"""

import base64
from contextlib import ExitStack
from ctypes import CDLL, c_char_p, c_int, c_long, c_void_p
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import os
from pathlib import Path
import secrets
import ssl
import sys
from tempfile import TemporaryDirectory


# X.509 signature algorithm ecdsa-with-SHA256.
_SIGNATURE = bytes.fromhex("300a06082a8648ce3d040302")
# X.509 version 3 and the P-256 subject public key algorithm identifiers.
_VERSION = bytes.fromhex("a003020102")
_SPKI_PREFIX = bytes.fromhex("3059301306072a8648ce3d020106082a8648ce3d030107034200")
DEFAULT_NAME = "Room"
MBSTRING_UTF8 = 0x1000


def _der(tag, value):
    length = len(value)
    if length < 128:
        size = bytes([length])
    else:
        encoded = length.to_bytes((length.bit_length() + 7) // 8, "big")
        size = bytes([0x80 + len(encoded)]) + encoded
    return bytes([tag]) + size + value


def _name(common_name):
    utf8 = common_name.encode("utf-8")
    if not 1 <= len(utf8) <= 64:
        raise ValueError("A certificate name needs 1 to 64 bytes.")
    # Name ::= SEQUENCE { SET { SEQUENCE { id-at-commonName, UTF8String } } }
    attribute = _der(0x30, bytes.fromhex("0603550403") + _der(0x0c, utf8))
    return _der(0x30, _der(0x31, attribute))


def pem_key(pkcs8):
    return b"-----BEGIN PRIVATE KEY-----\n" + base64.encodebytes(pkcs8) + b"-----END PRIVATE KEY-----\n"


def room_certificate(spki, sign, *, name=DEFAULT_NAME, now=None):
    """A one-day, server-auth certificate (DER) for a P-256 SPKI, signed by ``sign(tbs) -> DER ECDSA``."""
    now = now or datetime.now(timezone.utc)
    start = _der(0x18, (now - timedelta(minutes=15)).strftime("%Y%m%d%H%M%SZ").encode("ascii"))
    end = _der(0x18, (now + timedelta(days=1)).strftime("%Y%m%d%H%M%SZ").encode("ascii"))
    serial = _der(0x02, bytes([secrets.randbelow(127) + 1]) + secrets.token_bytes(14))
    constraints = _der(0x30, bytes.fromhex("0603551d1304023000"))
    server_auth = _der(0x30, bytes.fromhex("0603551d25") +
                       _der(0x04, _der(0x30, bytes.fromhex("06082b06010505070301"))))
    extensions = _der(0xa3, _der(0x30, constraints + server_auth))
    subject = _name(name)
    body = _der(0x30, _VERSION + serial + _SIGNATURE + subject + _der(0x30, start + end) +
                subject + spki + extensions)
    return _der(0x30, body + _SIGNATURE + _der(0x03, b"\x00" + sign(body)))


def server_context(private_key, certificate):
    """A TLS 1.3 server context for a PEM private key and a DER certificate."""
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_3
    context.num_tickets = 0
    with TemporaryDirectory(prefix="room-identity-") as directory:
        key = Path(directory) / "key.pem"
        key.touch(mode=0o600)
        key.write_bytes(private_key)
        cert = Path(directory) / "cert.pem"
        cert.write_text(ssl.DER_cert_to_PEM_cert(certificate), encoding="ascii")
        context.load_cert_chain(cert, key)
    return context


@dataclass(frozen=True)
class RoomIdentity:
    """A host's TLS server context and the DER certificate guests pin."""

    context: ssl.SSLContext = field(repr=False)
    certificate: bytes = field(repr=False)

    @property
    def fingerprint(self):
        """The full SHA-256 certificate hash."""
        return sha256(self.certificate).digest()

    @classmethod
    def from_key(cls, private_key, spki, sign, *, name=DEFAULT_NAME):
        """Certify an existing P-256 key: PEM private key, DER SPKI and an ECDSA-SHA256 signer."""
        certificate = room_certificate(spki, sign, name=name)
        return cls(server_context(private_key, certificate), certificate)


def native_key(platform):
    """``(PEM private key, DER SPKI, sign)`` from the platform key provider, or None when it is not compiled in."""
    if platform == "iOS":
        from rubicon.objc import ObjCClass
        from rubicon.objc.api import py_from_ns

        try:
            key = ObjCClass("CURoomIdentity").new()
        except NameError:
            return None
        return (py_from_ns(key.privatePEM()), _SPKI_PREFIX + py_from_ns(key.publicPoint()),
                lambda data: py_from_ns(key.signature_(data)))
    if platform == "android":
        from java import jclass

        try:
            key = jclass("io.github.ispaure.commonutils.RoomIdentity")()
        except Exception as error:
            # Chaquopy reports a class missing from the APK as a Java NoClassDefFoundError
            # (or ClassNotFoundException), whose name and message both carry the Java type.
            if any(missing in f"{type(error).__name__} {error}"
                   for missing in ("ClassNotFound", "NoClassDefFound")):
                return None
            raise
        return pem_key(bytes(key.privatePKCS8())), bytes(key.publicSPKI()), lambda data: bytes(key.signature(data))
    return None


def _crypto_candidates():
    """Where the interpreter's OpenSSL 3 libcrypto can be loaded from, most specific first."""
    import _ssl

    # On iOS __file__ is the .fwork marker and origin is the signed framework.
    origin = getattr(_ssl.__spec__, "origin", None)
    if origin and origin != "built-in":
        yield lambda: CDLL(origin)
        if os.name == "nt":
            # Windows does not resolve symbols through _ssl.pyd's imports: load the
            # libcrypto-3 DLL (libcrypto-3-arm64.dll on ARM64) shipped beside it.
            for library in sorted(Path(origin).parent.glob("libcrypto-3*.dll")):
                yield lambda library=library: CDLL(str(library))
    if sys.platform != "darwin":
        # A statically linked _ssl (python-build-standalone on Linux) has no library
        # of its own: use the system's OpenSSL 3. macOS's /usr/lib stub would abort.
        from ctypes.util import find_library

        name = find_library("crypto") or find_library("libcrypto-3")
        if name:
            yield lambda: CDLL(name)


def _crypto_library():
    if hasattr(sys, "getandroidapilevel") or sys.platform == "android":
        return CDLL("libcrypto_python.so")
    for load in _crypto_candidates():
        try:
            library = load()
            library.EVP_PKEY_Q_keygen  # OpenSSL 3, which the identity needs
        except (OSError, AttributeError):
            continue
        return library
    raise OSError("Could not find OpenSSL 3 for the room identity.")


def openssl_identity(*, name=DEFAULT_NAME):
    """Create the whole identity with the interpreter's OpenSSL 3 through ctypes."""
    lib = _crypto_library()
    ptr, string, integer, long = c_void_p, c_char_p, c_int, c_long

    def function(symbol, result, *arguments):
        call = getattr(lib, symbol)
        call.argtypes, call.restype = arguments, result
        return call

    def checked(result):
        if not result or result < 0:
            raise OSError("Could not create the room identity.")
        return result

    with TemporaryDirectory(prefix="room-identity-") as temporary, ExitStack() as owned:
        def own(value, destructor):
            checked(value)
            owned.callback(function(destructor, None, ptr), value)
            return value

        keygen = function("EVP_PKEY_Q_keygen", ptr, ptr, string, string)
        key = own(keygen(None, None, b"EC", string(b"P-256")), "EVP_PKEY_free")
        cert = own(function("X509_new", ptr)(), "X509_free")
        serial = checked(function("X509_get_serialNumber", ptr, ptr)(cert))
        checked(function("ASN1_INTEGER_set", integer, ptr, long)(serial, secrets.randbelow(2**30) + 1))
        subject = checked(function("X509_get_subject_name", ptr, ptr)(cert))
        checked(function("X509_NAME_add_entry_by_txt", integer, ptr, string, integer, string, integer,
                         integer, integer)(subject, b"CN", MBSTRING_UTF8, name.encode("utf-8"), -1, -1, 0))
        checked(function("X509_set_issuer_name", integer, ptr, ptr)(cert, subject))
        checked(function("X509_set_pubkey", integer, ptr, ptr)(cert, key))
        for getter, offset in (("X509_getm_notBefore", -60), ("X509_getm_notAfter", 86400)):
            date = checked(function(getter, ptr, ptr)(cert))
            checked(function("X509_gmtime_adj", ptr, ptr, long)(date, offset))
        digest = checked(function("EVP_sha256", ptr)())
        checked(function("X509_sign", integer, ptr, ptr, ptr)(cert, key, digest))

        pem = Path(temporary) / "identity.pem"
        pem.touch(mode=0o600, exist_ok=False)
        bio = checked(function("BIO_new_file", ptr, string, string)(os.fsencode(pem), b"wb"))
        try:
            checked(function("PEM_write_bio_X509", integer, ptr, ptr)(bio, cert))
            checked(function("PEM_write_bio_PrivateKey", integer, ptr, ptr, ptr, ptr, integer, ptr, ptr)(
                bio, key, None, None, 0, None, None))
        finally:
            function("BIO_free", integer, ptr)(bio)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_3
        context.num_tickets = 0
        context.load_cert_chain(pem)
        text = pem.read_text("ascii")
        certificate = text.split("-----END CERTIFICATE-----")[0] + "-----END CERTIFICATE-----\n"
        return RoomIdentity(context, ssl.PEM_cert_to_DER_cert(certificate))


def current_platform():
    if sys.platform == "ios":
        return "iOS"
    if sys.platform == "android" or hasattr(sys, "getandroidapilevel"):
        return "android"
    return sys.platform


def create_identity(platform=None, *, name=DEFAULT_NAME):
    """A fresh identity from the native key provider, falling back to the interpreter's OpenSSL."""
    key = native_key(platform or current_platform())
    if key is not None:
        return RoomIdentity.from_key(*key, name=name)
    return openssl_identity(name=name)
