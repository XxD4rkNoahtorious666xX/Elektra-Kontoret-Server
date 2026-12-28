"""Tester den faktiske EKS-adapteren uten Windows, Spotify og Tkinter."""
import ast
import queue
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace


def load_function(name, namespace):
    module = ast.parse(Path(__file__).with_name("Server.py").read_text(encoding="utf-8"))
    main = next(node for node in module.body if isinstance(node, ast.FunctionDef) and node.name == "main")
    node = next(node for node in main.body if isinstance(node, ast.FunctionDef) and node.name == name)
    exec(compile(ast.Module(body=[node], type_ignores=[]), "Server.py", "exec"), namespace)
    return namespace[name]


class ServerDispatchTests(unittest.TestCase):
    def test_uses_current_light_backend_and_database_path(self):
        calls = []
        ns = dict(closing=threading.Event(), Musikk_Spilles=False, gjeldende_sang=None,
                  godta_kort=True, godta_knapp=True, LIGHT_SYSTEM="ELC+",
                  database_path="actual-local-db",
                  db=SimpleNamespace(Hent_tabell=lambda path: calls.append(("db", path)) or [1]),
                  kjør_funksjon=lambda cmd, args: calls.append((cmd, args)) or True)
        fn = load_function("kjør_elink_funksjon", ns)
        self.assertEqual(fn("get_status", [])["lys_system"], "ELC+")
        self.assertTrue(fn("light_input", ["Fest", 255]))
        self.assertEqual(fn("get_database", ["min_database.db"]), [1])
        self.assertEqual(calls, [("light_input", ["Fest", 255]), ("db", "actual-local-db")])
        ns["LIGHT_SYSTEM"] = "QLC+"
        with self.assertRaises(ValueError):
            fn("light_input", ["Fest", 255])
        self.assertTrue(fn("light_input", ["/Fest", 255]))
        ns["closing"].set()
        with self.assertRaises(RuntimeError):
            fn("get_status", [])

    def test_queue_admits_only_one_playback_request(self):
        ns = dict(threading=threading, closing=threading.Event(), Musikk_Spilles=False,
                  stopp_musikk=False, song_request_lock=threading.Lock(), song_request=[None],
                  finnes_sang=lambda name: True, sang_queue=queue.Queue(), logg=lambda *args: None,
                  ULG=None)
        fn = load_function("queue_song", ns)
        results=[]
        workers=[threading.Thread(target=lambda: results.append(fn(["Test",True,1,False,"",""])))
                 for _ in range(12)]
        for t in workers: t.start()
        for t in workers: t.join()
        self.assertEqual(results.count(1), 1)
        self.assertEqual(ns["sang_queue"].qsize(), 1)
        self.assertEqual(fn([None,False,1]), 3)
        self.assertTrue(ns["stopp_musikk"])


if __name__ == "__main__":
    unittest.main()
