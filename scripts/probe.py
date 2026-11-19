"""Health probe used by the PowerShell scripts, with real certificate verification.

PowerShell 5.1 cannot verify a certificate against a CA that is not in the Windows store without
turning verification off for the whole process; this probe verifies against the local CA file instead.

Usage: python scripts/probe.py URL [--ca CA_FILE] [--timeout SECONDS]
Exit codes: 0 answered (HTTP status < 500), 1 no answer / server error, 2 TLS verification failed,
            3 the port answered but not in the requested protocol (HTTP vs HTTPS).
"""
import argparse
import ssl
import sys
import urllib.error
import urllib.request
from pathlib import Path


def probe(url: str, ca: str | None, timeout: float) -> tuple[int, str]:
    if url.startswith("https://") and ca and not Path(ca).exists():
        return 2, f"chưa có CA cục bộ ({ca})"
    context = ssl.create_default_context(cafile=ca) if url.startswith("https://") else None
    try:
        with urllib.request.urlopen(url, timeout=timeout, context=context) as response:
            return (0 if response.status < 500 else 1), f"HTTP {response.status}"
    except urllib.error.HTTPError as error:
        return (0 if error.code < 500 else 1), f"HTTP {error.code}"
    except urllib.error.URLError as error:
        reason = error.reason
        if isinstance(reason, ssl.SSLCertVerificationError):
            return 2, f"chứng chỉ không hợp lệ: {reason.verify_message}"
        if isinstance(reason, ssl.SSLError):
            return 3, f"cổng không trả lời bằng HTTPS ({reason.reason})"
        return 1, str(reason)
    except (ConnectionError, TimeoutError, OSError) as error:
        # A TLS server receiving plain HTTP closes the connection; an HTTP server answers TLS garbage.
        return (3 if isinstance(error, (ConnectionResetError, ConnectionAbortedError)) else 1), str(error)
    except Exception as error:  # noqa: BLE001 - e.g. http.client.RemoteDisconnected / BadStatusLine
        return 3, type(error).__name__


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("url")
    parser.add_argument("--ca")
    parser.add_argument("--timeout", type=float, default=3)
    args = parser.parse_args()
    code, message = probe(args.url, args.ca, args.timeout)
    sys.stdout.reconfigure(encoding="utf-8")
    print(message)
    return code


if __name__ == "__main__":
    sys.exit(main())
