#!/usr/bin/python3 -I
"""Attend que le FreePBX réponde en SIP : dmodemd ne réessaie pas si son premier enregistrement échoue."""
import socket, sys, time, uuid

pbx = sys.argv[1]
while True:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.settimeout(3)
            s.connect((pbx, 5060))
            ip, port = s.getsockname()
            s.send((f"OPTIONS sip:{pbx} SIP/2.0\r\nVia: SIP/2.0/UDP {ip}:{port};branch=z9hG4bK{uuid.uuid4().hex};rport\r\n"
                    f"From: <sip:attente@{ip}>;tag=1\r\nTo: <sip:{pbx}>\r\nCall-ID: {uuid.uuid4().hex}\r\n"
                    "CSeq: 1 OPTIONS\r\nMax-Forwards: 5\r\nContent-Length: 0\r\n\r\n").encode())
            if s.recv(2048).startswith(b"SIP/2.0"):
                break
    except OSError:
        pass
    time.sleep(3)
