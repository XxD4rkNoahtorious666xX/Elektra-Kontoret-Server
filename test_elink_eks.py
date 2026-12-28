"""Kjør med python -m unittest test_elink_eks (med elektra-elink installert)."""
import socket
import time
import unittest
from elink import ELink
from ELink_Manager import ELinkManager, validate_args


def port(kind):
    with socket.socket(socket.AF_INET, kind) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class Tests(unittest.TestCase):
    def test_validation(self):
        self.assertEqual(validate_args("spill_sang", ["Test", 1, .5, 0, None, ""]),
                         ["Test", True, .5, False, "", ""])
        self.assertEqual(validate_args("spill_sang_fra_kort", ["123"]), ["min_database.db", "123"])
        for command, args in [
                ("spill_sang", ["../Test", True, 1, True, "", ""]),
                ("spill_sang", ["Test", True, 1.1, True, "", ""]),
                ("get_database", ["other.db"]),
                ("qlc_input", ["/Test", 256])]:
            with self.assertRaises(ValueError):
                validate_args(command, args)

    def test_round_trip_native(self):
        udp = port(socket.SOCK_DGRAM)
        calls = []
        token = "TEST_ONLY_0123456789"
        def dispatch(command, args):
            calls.append((command, args))
            return {"spiller": False}
        manager = ELinkManager(device_id="EKS-Server", tcp_port=port(socket.SOCK_STREAM),
                               udp_port=udp, broadcast_ip="127.255.255.255",
                               devices={"Client": {"token": token, "commands": ["get_status"]}},
                               dispatch=dispatch, log=lambda _: None)
        client = ELink("Client", connect_port=port(socket.SOCK_STREAM), search_port=udp,
                       network_broadcast_ip="127.255.255.255", broadcast_interval=.15)
        client.add_connection("EKS-Server")
        manager.start()
        try:
            client.start()
            deadline = time.monotonic() + 12
            while not client.is_connected("EKS-Server"):
                self.assertLess(time.monotonic(), deadline, "Discovery timeout")
                time.sleep(.05)
            def call(i, cmd, auth):
                self.assertTrue(client.send("EKS-Server", {"request_id": i, "command": cmd,
                                                            "args": [], "token": auth}))
                item = client.receive(timeout=5)
                self.assertIsNotNone(item)
                sender, payload = item
                self.assertEqual(sender, "EKS-Server")
                self.assertEqual(payload["request_id"], i)
                return payload
            self.assertFalse(call(1, "get_status", "bad")["success"])
            self.assertFalse(call(2, "get_lydklipp", token)["success"])
            self.assertTrue(call(3, "get_status", token)["success"])
            self.assertEqual(calls, [("get_status", [])])
        finally:
            client.stop()
            manager.stop()


if __name__ == "__main__":
    unittest.main()
