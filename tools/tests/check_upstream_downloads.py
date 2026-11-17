#!/usr/bin/env python3
"""Check upstream wget HTTP, HTTPS and certificate handling against local servers."""

import sys as _a20_sys
from pathlib import Path as _A20Path
_a20_suite_tools = _A20Path(__file__).resolve().parents[1]
_a20_sys.path[:0] = [str(_a20_suite_tools), str(_a20_suite_tools / "fs"), str(_a20_suite_tools.parent.parent / "tools"), str(_a20_suite_tools.parent.parent / "tools/cli")]
import argparse
import hashlib
import http.server
import importlib.util
import json
from pathlib import Path
import ssl
import subprocess
import sys
import tempfile
import threading

ROOT = Path(__file__).resolve().parents[3]
PAYLOAD = b"A20 upstream download regression\n" + bytes(range(256)) * 16


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/redirect":
            self.send_response(302)
            self.send_header("Location", "/payload")
            self.end_headers()
        elif self.path == "/payload":
            self.send_response(200)
            self.send_header("Content-Length", str(len(PAYLOAD)))
            self.end_headers()
            self.wfile.write(PAYLOAD)
        else:
            self.send_error(404)

    def log_message(self, *args):
        pass


def check(args):
    args.out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="a20-download-") as directory:
        stage = Path(directory)
        cert, key = stage / "cert.pem", stage / "key.pem"
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2",
                        "-keyout", str(key), "-out", str(cert), "-subj", "/CN=localhost",
                        "-addext", "subjectAltName=DNS:localhost,IP:10.0.2.2"],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        plain = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        secure = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.maximum_version = ssl.TLSVersion.TLSv1_2
        context.set_ciphers("AES128-GCM-SHA256:ECDHE-RSA-AES128-GCM-SHA256")
        context.load_cert_chain(cert, key)
        secure.socket = context.wrap_socket(secure.socket, server_side=True)
        for server in (plain, secure):
            threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            receipt = {"provider": str(args.busybox.resolve()), "checks": []}
            def fetch(url, success, trusted=False):
                import os
                env = os.environ.copy()
                if trusted:
                    env["SSL_CERT_FILE"] = str(cert)
                else:
                    env.pop("SSL_CERT_FILE", None)
                target = stage / "download"
                target.unlink(missing_ok=True)
                result = subprocess.run([str(args.busybox.resolve()), "wget", "-Y", "off", "-T", "10", "-O", str(target), url],
                                        env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=20)
                if (result.returncode == 0) != success:
                    raise ValueError(result.stdout.decode(errors="replace"))
                if success and target.read_bytes() != PAYLOAD:
                    raise ValueError("downloaded bytes differ")
            fetch(f"http://localhost:{plain.server_port}/redirect", True)
            receipt["checks"].append("HTTP redirect and binary payload")
            fetch(f"http://localhost:{plain.server_port}/missing", False)
            receipt["checks"].append("HTTP 404 fails")
            fetch(f"https://localhost:{secure.server_port}/payload", True)
            receipt["checks"].append("internal TLS with self-signed certificate and binary payload")
            fetch(f"https://localhost:{secure.server_port}/payload", True, trusted=True)
            receipt["checks"].append("HTTPS payload with SSL_CERT_FILE set")
            receipt["certificate_validation"] = "not provided by BusyBox internal TLS"
            if args.kernel:
                sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tests/tools/qemu")]
                spec = importlib.util.spec_from_file_location("download_shell", ROOT / "tests/tools/qemu/check_serial_shell.py")
                shell = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(shell)
                original = shell.commands
                digest = hashlib.sha256(PAYLOAD).hexdigest()
                probes = (
                    f'/bin/busybox wget -Y off -T 15 -O /tmp/a20-http http://10.0.2.2:{plain.server_port}/redirect '
                    f'&& /bin/busybox sha256sum /tmp/a20-http | /bin/busybox grep -q {digest} && echo A20_\'HTTP_OK\'',
                    f'/bin/busybox wget -Y off -T 15 -O /tmp/a20-https https://10.0.2.2:{secure.server_port}/payload '
                    f'&& /bin/busybox sha256sum /tmp/a20-https | /bin/busybox grep -q {digest} && echo A20_\'HTTPS_OK\'',
                )
                shell.commands = lambda *a: probes + original(*a)
                bootargs = "a20.dhcp=0 a20.ip=10.0.2.15 a20.netmask=255.255.255.0"
                with shell.qemu_command("x86_64", args.kernel.resolve(), 512) as command:
                    command += ["-netdev", "user,id=download", "-device", "virtio-net-pci,netdev=download",
                                "-append", bootargs, "-fw_cfg", "name=opt/x86/cmdline,string=" + bootargs]
                    output, status = shell.run(command, 90, "poweroff")
                (args.out / "serial.log").write_bytes(output)
                text = output.decode(errors="replace")
                shell.validate_output(text, status, "poweroff")
                for marker in ("A20_HTTP_OK", "A20_HTTPS_OK"):
                    if marker not in text.replace("\r", "").splitlines():
                        raise ValueError("missing guest download marker: " + marker)
                receipt["checks"].append("A20OS guest HTTP and HTTPS payloads")
                # The initramfs intentionally has no OpenSSL/CA bundle. BusyBox
                # internal TLS warns that certificate validation is unavailable.
                receipt["guest_certificate_validation"] = "not provided by internal TLS"
            receipt["status"] = "passed"
            (args.out / "result.json").write_text(json.dumps(receipt, indent=2) + "\n")
            print("PASS:", "; ".join(receipt["checks"]))
        finally:
            for server in (plain, secure):
                server.shutdown()
                server.server_close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--busybox", type=Path, required=True)
    parser.add_argument("--kernel", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    check(parser.parse_args())
