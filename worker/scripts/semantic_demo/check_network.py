"""Quick Windows network diagnostic for Gemini / httpx connectivity."""

import os
import socket
import urllib.request

from dotenv import load_dotenv
import httpx

load_dotenv()


def run_test(name, fn):
    try:
        print(f"[OK]  {name}: {fn()}")
    except Exception as exc:
        print(f"[ERR] {name}: {type(exc).__name__}: {exc}")


print("=== Network Diagnostic ===")
print("Env proxy vars:", {k: v for k, v in os.environ.items() if "proxy" in k.lower()})
print("System proxies:", urllib.request.getproxies())

run_test(
    "IPv4 DNS (AF_INET)",
    lambda: socket.getaddrinfo("generativelanguage.googleapis.com", 443, socket.AF_INET, socket.SOCK_STREAM)[0][4],
)
run_test(
    "Any DNS (AF_UNSPEC)",
    lambda: socket.getaddrinfo("generativelanguage.googleapis.com", 443, 0, socket.SOCK_STREAM)[0][4],
)
run_test(
    "urllib HTTPS",
    lambda: urllib.request.urlopen("https://generativelanguage.googleapis.com", timeout=5).status,
)
run_test(
    "httpx default (generativelanguage)",
    lambda: httpx.get("https://generativelanguage.googleapis.com", timeout=5).status_code,
)
run_test(
    "httpx forced IPv4 (0.0.0.0)",
    lambda: httpx.Client(transport=httpx.HTTPTransport(local_address="0.0.0.0"), timeout=5)
    .get("https://generativelanguage.googleapis.com")
    .status_code,
)
run_test(
    "httpx google.com",
    lambda: httpx.get("https://www.google.com", timeout=5).status_code,
)
