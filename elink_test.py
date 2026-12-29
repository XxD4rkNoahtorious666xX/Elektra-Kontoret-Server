"""Prøv E-Link 0.3-tilkobling, ECS-kommandoer og valgfri MP3-opplasting."""
import argparse
import getpass
import json
from eks_config import CLIENT_DEFAULTS
from eks_protocol import LinkClient

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--id",default="EKS-Test")
    parser.add_argument("--server",default="EKS-Server")
    parser.add_argument("--tcp",type=int,default=15002)
    parser.add_argument("--udp",type=int,default=25001)
    parser.add_argument("--broadcast-ip",default="255.255.255.255")
    parser.add_argument("--command",default="get_status")
    parser.add_argument("--args",default="[]")
    parser.add_argument("--mp3")
    parser.add_argument("--token",action="store_true",help="Spør etter felles token")
    args=parser.parse_args()
    client=LinkClient(dict(CLIENT_DEFAULTS,elink_id=args.id,elink_server_id=args.server,
                           elink_tcp_port=args.tcp,elink_udp_port=args.udp,
                           elink_broadcast_ip=args.broadcast_ip,
                           elink_token=getpass.getpass("Token: ") if args.token else ""))
    try:
        if args.mp3:
            print(client.upload(args.mp3,lambda n:print(f"{n}%")))
        else:
            print(json.dumps(client.request(args.command,json.loads(args.args)),ensure_ascii=False,indent=2))
    finally:
        client.close()

if __name__=="__main__":main()
