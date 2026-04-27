#!/usr/bin/env python3
"""
LogStream Agent
Ships structured log lines from this host to the ingestor over TCP.

Usage:
  logstream-agent --ingestor host:9000 --service my-app --tail /var/log/app.log
  echo '{"level":"INFO","message":"hello"}' | logstream-agent --ingestor host:9000 --service my-app

Install as systemd service:
  sudo python agent.py install --ingestor 10.0.0.1:9000 --service my-app --tail /var/log/app.log
"""

import argparse
import json
import os
import platform
import socket
import sys
import time
import subprocess


HOSTNAME = platform.node()


# ---------------------------------------------------------------------------
# TCP sender
# ---------------------------------------------------------------------------

class TCPSender:
    def __init__(self, host: str, port: int):
        self.host = host
        self.port = port
        self._sock: socket.socket | None = None

    def _connect(self):
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.connect((self.host, self.port))
        self._sock = s

    def send(self, event: dict):
        for attempt in range(3):
            try:
                if self._sock is None:
                    self._connect()
                line = json.dumps(event) + "\n"
                self._sock.sendall(line.encode())
                return
            except (BrokenPipeError, ConnectionResetError, OSError):
                self._sock = None
                if attempt == 2:
                    raise
                time.sleep(0.5 * (attempt + 1))

    def close(self):
        if self._sock:
            self._sock.close()
            self._sock = None


# ---------------------------------------------------------------------------
# Log tail
# ---------------------------------------------------------------------------

def tail_file(path: str):
    """Generator that yields new lines appended to a file (like tail -F)."""
    with open(path) as f:
        f.seek(0, 2)        # seek to end
        while True:
            line = f.readline()
            if line:
                yield line.rstrip()
            else:
                time.sleep(0.1)


def read_stdin():
    for line in sys.stdin:
        yield line.rstrip()


def parse_line(line: str, service: str) -> dict:
    """Try to parse JSON, else wrap as plain message."""
    try:
        event = json.loads(line)
        if not isinstance(event, dict):
            raise ValueError
    except (json.JSONDecodeError, ValueError):
        event = {"message": line, "level": "INFO"}

    event.setdefault("host", HOSTNAME)
    event.setdefault("service", service)
    event.setdefault("level", "INFO")
    event.setdefault("message", line)
    event.setdefault("payload", {})
    return event


# ---------------------------------------------------------------------------
# systemd unit generator
# ---------------------------------------------------------------------------

UNIT_TEMPLATE = """\
[Unit]
Description=LogStream Agent ({service})
After=network.target

[Service]
ExecStart=/usr/bin/python3 {script} --ingestor {ingestor} --service {service}{tail_arg}
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
"""

def install_systemd(args):
    tail_arg = f" --tail {args.tail}" if args.tail else ""
    unit = UNIT_TEMPLATE.format(
        service=args.service,
        script=os.path.abspath(__file__),
        ingestor=args.ingestor,
        tail_arg=tail_arg,
    )
    unit_path = f"/etc/systemd/system/logstream-{args.service}.service"
    with open(unit_path, "w") as f:
        f.write(unit)
    subprocess.run(["systemctl", "daemon-reload"], check=True)
    subprocess.run(["systemctl", "enable", "--now", f"logstream-{args.service}"], check=True)
    print(f"Installed and started: {unit_path}")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    p = argparse.ArgumentParser(description="LogStream Agent")
    p.add_argument("--ingestor", required=True, help="host:port of ingestor TCP server")
    p.add_argument("--service",  required=True, help="service name tag")
    p.add_argument("--tail",     help="path to log file to tail (omit to read stdin)")
    p.add_argument("install",    nargs="?",      help="install as systemd service (requires root)")
    args = p.parse_args()

    if args.install == "install":
        install_systemd(args)
        return

    host, port = args.ingestor.rsplit(":", 1)
    sender = TCPSender(host, int(port))

    source = tail_file(args.tail) if args.tail else read_stdin()

    print(f"[agent] shipping logs from {'file:' + args.tail if args.tail else 'stdin'} → {args.ingestor}", flush=True)

    try:
        for line in source:
            if not line:
                continue
            event = parse_line(line, args.service)
            sender.send(event)
    except KeyboardInterrupt:
        pass
    finally:
        sender.close()


if __name__ == "__main__":
    main()
