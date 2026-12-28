"""Enkel PC-klient for EKS over E-Link."""
import argparse
import getpass
import json
import time
import uuid
from elink import ELink



def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--id", default="EKS-Test")
    parser.add_argument("--server", default="EKS-Server")
    parser.add_argument("--tcp", type=int, default=15002)
    parser.add_argument("--udp", type=int, default=25001)
    parser.add_argument("--broadcast-ip", default="255.255.255.255")
    parser.add_argument("--command", default="get_status")
    parser.add_argument("--args", default="[]", help="JSON-liste")
    args = parser.parse_args()
    payload_args = json.loads(args.args)
    token = getpass.getpass("Token for enheten: ")
    rid = uuid.uuid4().hex
    link = ELink(args.id, connect_port=args.tcp, search_port=args.udp,
                 network_broadcast_ip=args.broadcast_ip)
    link.add_connection(args.server)
    with link:
        print(f"Venter på {args.server} ...")
        deadline = time.monotonic() + 20
        while not link.is_connected(args.server):
            if time.monotonic() >= deadline:
                raise SystemExit("Tilkobling feilet – kontroller ID, UDP-port og brannmur.")
            time.sleep(0.1)
        if not link.send(args.server, {"request_id": rid, "command": args.command,
                                       "args": payload_args, "token": token}):
            raise SystemExit("Kunne ikke sende kommandoen.")
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            item = link.receive(timeout=0.5)
            if item:
                sender, reply = item
                if sender == args.server and reply.get("request_id") == rid:
                    print(json.dumps(reply, ensure_ascii=False, indent=2))
                    return
        raise SystemExit("Serveren svarte ikke innen 10 sekunder.")


if __name__ == "__main__":
    main()
