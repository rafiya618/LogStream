#!/usr/bin/env python3
"""
Send fake log events to the ingestor for demo/testing.
Usage: python demo_logs.py --ingestor localhost:9000 --rate 5
"""
import argparse
import json
import random
import socket
import time

SERVICES = ["api-gateway", "auth-service", "billing", "mailer", "worker"]
LEVELS   = ["DEBUG", "INFO", "INFO", "INFO", "WARN", "ERROR"]
MESSAGES = [
    "Request handled in {ms}ms",
    "Cache miss for key user:{id}",
    "DB query took {ms}ms",
    "Payment processed for order {id}",
    "Email queued for user {id}",
    "Retry attempt {n} for job {id}",
    "Connection pool exhausted",
    "Rate limit hit for IP 10.0.{a}.{b}",
    "Worker picked up task {id}",
]

def random_event():
    msg = random.choice(MESSAGES).format(
        ms=random.randint(1, 500),
        id=random.randint(1000, 9999),
        n=random.randint(1, 3),
        a=random.randint(0, 255),
        b=random.randint(0, 255),
    )
    return {
        "service": random.choice(SERVICES),
        "level":   random.choice(LEVELS),
        "message": msg,
        "payload": {"req_id": f"req_{random.randint(10000,99999)}"},
    }

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--ingestor", default="localhost:9000")
    p.add_argument("--rate", type=float, default=3, help="events/sec")
    args = p.parse_args()

    host, port = args.ingestor.rsplit(":", 1)
    s = socket.create_connection((host, int(port)))
    print(f"Connected to {args.ingestor}. Sending {args.rate} events/sec. Ctrl+C to stop.")
    try:
        while True:
            event = random_event()
            s.sendall((json.dumps(event) + "\n").encode())
            time.sleep(1 / args.rate)
    except KeyboardInterrupt:
        pass
    finally:
        s.close()

if __name__ == "__main__":
    main()
