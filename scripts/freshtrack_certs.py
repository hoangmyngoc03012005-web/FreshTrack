"""Local TLS certificates for FreshTrack HTTPS (NFR03, TC37). Free: uses the `cryptography` package.

A local certificate authority (CA) signs one server certificate for `localhost` and `127.0.0.1`.
Files live outside the project, in %LOCALAPPDATA%\\FreshTrack\\certs (never in the source tree):
    ca.pem, ca-key.pem          local CA (10 years)
    server.pem, server-key.pem  server certificate (397 days), SAN: DNS localhost, IP 127.0.0.1

`ensure` creates what is missing and replaces only what is invalid (expired or expiring within
30 days, wrong SAN, not signed by the CA, key mismatch). A valid CA is never replaced, so a CA the
user chose to trust keeps working. Nothing here touches the Windows certificate store; installing
the CA there is a separate, manual step (scripts\\trust-ca.ps1).

Usage:  python scripts/freshtrack_certs.py ensure|check|paths [--dir DIR]
Exit code 0 when the certificates are valid at the end, 1 otherwise.
"""
import argparse
import datetime as dt
import ipaddress
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

DNS_NAMES = ("localhost",)
IP_ADDRESSES = ("127.0.0.1",)
CA_DAYS, SERVER_DAYS, RENEW_BEFORE = 3650, 397, dt.timedelta(days=30)
CA_NAME = "FreshTrack Local Development CA"


def default_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(base) / "FreshTrack" / "certs"


@dataclass(frozen=True)
class Paths:
    folder: Path

    @property
    def ca(self) -> Path: return self.folder / "ca.pem"
    @property
    def ca_key(self) -> Path: return self.folder / "ca-key.pem"
    @property
    def server(self) -> Path: return self.folder / "server.pem"
    @property
    def server_key(self) -> Path: return self.folder / "server-key.pem"


def _now() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


def _write_key(path: Path, key) -> None:
    path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    restrict_to_current_user(path)


def _load_cert(path: Path) -> x509.Certificate | None:
    try:
        return x509.load_pem_x509_certificate(path.read_bytes())
    except (OSError, ValueError):
        return None


def _load_key(path: Path):
    try:
        return serialization.load_pem_private_key(path.read_bytes(), password=None)
    except (OSError, ValueError, TypeError):
        return None


def _same_key(cert: x509.Certificate, key) -> bool:
    fmt = (serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    return key is not None and cert.public_key().public_bytes(*fmt) == key.public_key().public_bytes(*fmt)


# --- private key file access (Windows ACL) -----------------------------------------------------


def _current_user() -> str:
    return f"{os.environ.get('USERDOMAIN', '')}\\{os.environ.get('USERNAME', '')}".lstrip("\\")


def restrict_to_current_user(path: Path) -> None:
    """Remove inherited permissions; only the current user (and SYSTEM) may read the key."""
    if os.name != "nt":
        path.chmod(0o600)
        return
    # /reset drops every explicit entry; /inheritance:r then drops the inherited ones, leaving only these two.
    subprocess.run(["icacls", str(path), "/reset"], check=True, capture_output=True)
    subprocess.run(["icacls", str(path), "/inheritance:r", "/grant:r", f"{_current_user()}:F", "*S-1-5-18:F"],
                   check=True, capture_output=True)


def key_access_problems(path: Path) -> list[str]:
    if os.name != "nt":
        return [] if path.stat().st_mode & 0o077 == 0 else [f"{path.name}: người khác có quyền đọc"]
    out = subprocess.run(["icacls", str(path)], capture_output=True, text=True, encoding="oem", errors="replace").stdout
    allowed = {_current_user().lower(), "nt authority\\system"}
    problems = []
    for line in out.splitlines():
        line = line.replace(str(path), "").strip()
        if ":(" not in line:
            continue
        principal = line.split(":(", 1)[0].strip().lower()
        if principal not in allowed:
            problems.append(f"{path.name}: {principal} có quyền truy cập")
    return problems


# --- creation ----------------------------------------------------------------------------------


def _create_ca(p: Paths) -> None:
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, CA_NAME), x509.NameAttribute(NameOID.ORGANIZATION_NAME, "FreshTrack (Nhóm 38)")])
    now = _now()
    cert = (
        x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - dt.timedelta(minutes=5)).not_valid_after(now + dt.timedelta(days=CA_DAYS))
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(x509.KeyUsage(digital_signature=True, key_cert_sign=True, crl_sign=True, content_commitment=False,
                                     key_encipherment=False, data_encipherment=False, key_agreement=False,
                                     encipher_only=False, decipher_only=False), critical=True)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
        .sign(key, hashes.SHA256())
    )
    _write_key(p.ca_key, key)
    p.ca.write_bytes(cert.public_bytes(serialization.Encoding.PEM))


def _create_server(p: Paths) -> None:
    ca_cert, ca_key = _load_cert(p.ca), _load_key(p.ca_key)
    key = ec.generate_private_key(ec.SECP256R1())
    now = _now()
    san = [x509.DNSName(n) for n in DNS_NAMES] + [x509.IPAddress(ipaddress.ip_address(a)) for a in IP_ADDRESSES]
    cert = (
        x509.CertificateBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")]))
        .issuer_name(ca_cert.subject).public_key(key.public_key()).serial_number(x509.random_serial_number())
        .not_valid_before(now - dt.timedelta(minutes=5)).not_valid_after(now + dt.timedelta(days=SERVER_DAYS))
        .add_extension(x509.SubjectAlternativeName(san), critical=False)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(x509.KeyUsage(digital_signature=True, key_encipherment=False, content_commitment=False,
                                     data_encipherment=False, key_agreement=False, key_cert_sign=False, crl_sign=False,
                                     encipher_only=False, decipher_only=False), critical=True)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False)
        .sign(ca_key, hashes.SHA256())
    )
    _write_key(p.server_key, key)
    p.server.write_bytes(cert.public_bytes(serialization.Encoding.PEM))


# --- checks ------------------------------------------------------------------------------------


def ca_problems(p: Paths) -> list[str]:
    cert, key = _load_cert(p.ca), _load_key(p.ca_key)
    if cert is None or key is None:
        return ["chưa có CA cục bộ"]
    problems = []
    if not _same_key(cert, key):
        problems.append("khóa CA không khớp chứng chỉ CA")
    if cert.not_valid_after_utc - _now() < RENEW_BEFORE:
        problems.append(f"CA hết hạn ngày {cert.not_valid_after_utc:%d/%m/%Y}")
    try:
        if not cert.extensions.get_extension_for_class(x509.BasicConstraints).value.ca:
            problems.append("chứng chỉ CA không có quyền CA")
    except x509.ExtensionNotFound:
        problems.append("chứng chỉ CA thiếu BasicConstraints")
    return problems


def server_problems(p: Paths) -> list[str]:
    cert, key, ca = _load_cert(p.server), _load_key(p.server_key), _load_cert(p.ca)
    if cert is None or key is None:
        return ["chưa có chứng chỉ máy chủ"]
    problems = []
    if not _same_key(cert, key):
        problems.append("khóa máy chủ không khớp chứng chỉ")
    now = _now()
    if cert.not_valid_before_utc > now:
        problems.append("chứng chỉ máy chủ chưa có hiệu lực")
    if cert.not_valid_after_utc - now < RENEW_BEFORE:
        problems.append(f"chứng chỉ máy chủ hết hạn ngày {cert.not_valid_after_utc:%d/%m/%Y}")
    try:
        san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        dns = set(san.get_values_for_type(x509.DNSName))
        ips = {str(a) for a in san.get_values_for_type(x509.IPAddress)}
        missing = [n for n in DNS_NAMES if n not in dns] + [a for a in IP_ADDRESSES if a not in ips]
        if missing:
            problems.append("SAN thiếu " + ", ".join(missing))
    except x509.ExtensionNotFound:
        problems.append("chứng chỉ máy chủ thiếu SAN")
    if ca is None:
        problems.append("không có CA để kiểm tra chuỗi chứng chỉ")
    else:
        try:
            cert.verify_directly_issued_by(ca)  # issuer name and signature
        except (ValueError, TypeError, Exception):  # noqa: BLE001 - InvalidSignature and friends
            problems.append("chứng chỉ máy chủ không do CA cục bộ ký")
    return problems


def all_problems(p: Paths) -> list[str]:
    problems = ca_problems(p) + server_problems(p)
    for key_file in (p.ca_key, p.server_key):
        if key_file.exists():
            problems += key_access_problems(key_file)
    return problems


def ensure(folder: Path | None = None) -> tuple[list[str], list[str]]:
    """Create or repair. Returns (actions taken, problems remaining)."""
    p = Paths(folder or default_dir())
    p.folder.mkdir(parents=True, exist_ok=True)
    actions = []
    if ca_problems(p):
        _create_ca(p)
        actions.append("tạo CA cục bộ mới")
        _create_server(p)
        actions.append("tạo chứng chỉ máy chủ mới")
    elif server_problems(p):
        _create_server(p)
        actions.append("tạo lại chứng chỉ máy chủ")
    for key_file in (p.ca_key, p.server_key):
        if key_access_problems(key_file):
            restrict_to_current_user(key_file)
            actions.append(f"giới hạn quyền đọc {key_file.name}")
    return actions, all_problems(p)


def describe(folder: Path | None = None) -> dict:
    p = Paths(folder or default_dir())
    ca, server = _load_cert(p.ca), _load_cert(p.server)
    return {
        "folder": str(p.folder),
        "ca_expires": f"{ca.not_valid_after_utc:%d/%m/%Y}" if ca else None,
        "ca_sha1": ca.fingerprint(hashes.SHA1()).hex().upper() if ca else None,
        "server_expires": f"{server.not_valid_after_utc:%d/%m/%Y}" if server else None,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="FreshTrack local HTTPS certificates")
    parser.add_argument("command", choices=["ensure", "check", "paths"])
    parser.add_argument("--dir", type=Path, default=None)
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    p = Paths(args.dir or default_dir())
    if args.command == "paths":
        print(f"{p.folder}\n{p.ca}\n{p.server}\n{p.server_key}")
        return 0
    try:
        if args.command == "ensure":
            actions, problems = ensure(p.folder)
            for action in actions:
                print(f"Chứng chỉ: {action}")
        else:
            problems = all_problems(p)
    except (OSError, subprocess.CalledProcessError, ValueError) as error:
        print(f"LỖI chứng chỉ: không tạo hoặc đọc được chứng chỉ tại {p.folder}: {error}")
        return 1
    info = describe(p.folder)
    if problems:
        for problem in problems:
            print(f"LỖI chứng chỉ: {problem}")
        return 1
    print(f"Chứng chỉ hợp lệ: máy chủ đến {info['server_expires']}, CA đến {info['ca_expires']} ({info['folder']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
