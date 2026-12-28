import asyncio
import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from ai_agent_core.diary import Diary
from ai_agent_core.inference_core import Unavailable, choose, connect
from minecraft_agent_core import advice
from minecraft_agent_core.initiative import Idea
from minecraft_knowledge.vanilla import DEFAULT


class Served:
    """A model server that always gives the same reply."""
    def __init__(self, reply, delay=0):
        self.asked, outer = [], self
        self.gone = threading.Event()

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                outer.asked.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                outer.gone.wait(delay)
                try:
                    self.send_response(200)
                    self.end_headers()
                    self.wfile.write(json.dumps(dict(message=dict(content=reply if isinstance(reply, str) else json.dumps(reply)))).encode())
                except OSError:
                    pass

            def log_message(self, *_):
                pass

        self.server = HTTPServer(("127.0.0.1", 0), Handler)

    def __enter__(self):
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.settings = dict(provider="ollama", url=f"http://127.0.0.1:{self.server.server_port}", model="small")
        return self

    def __exit__(self, *_):
        self.gone.set()
        self.server.shutdown()
        self.server.server_close()


class InferenceTests(unittest.TestCase):
    def ask(self, reply, seconds=5, delay=0):
        with Served(reply, delay) as served:
            answer = asyncio.run(choose(connect(served.settings, seconds=seconds), "rules", "situation", ["farm", "trees"]))
            return answer, served.asked[0]

    def test_an_answer_names_one_of_the_options(self):
        answer, asked = self.ask(dict(reason="no\nfood", choice="farm"))
        self.assertEqual((answer.choice, answer.reason, answer.model), ("farm", "no food", "small"))
        self.assertEqual(asked["format"]["properties"]["choice"]["enum"], ["farm", "trees"])

    def test_anything_else_is_no_answer(self):
        for reply in (dict(reason="x", choice="fly"), dict(choice="farm"), "not json", ["farm"]):
            with self.assertRaises(Unavailable):
                self.ask(reply)

    def test_a_slow_or_absent_model_is_not_waited_for(self):
        with self.assertRaises(Unavailable):
            self.ask(dict(reason="", choice="farm"), seconds=.1, delay=3)
        gone = connect(dict(provider="ollama", url="http://127.0.0.1:9", model="small"), seconds=2)
        with self.assertRaises(Unavailable):
            asyncio.run(choose(gone, "", "", ["farm"]))

    def test_settings_are_checked(self):
        self.assertIsNone(connect(None))
        for change in (dict(provider="other"), dict(url="file:///etc/passwd"), dict(model=""), dict(key="x")):
            with self.assertRaises(ValueError):
                connect(dict(provider="ollama", url="http://localhost:1", model="small") | change)


class QuestionTests(unittest.TestCase):
    def test_the_facts_are_worked_out(self):
        jobs = advice.choices([Idea("farm"), Idea("mine", "coal")], DEFAULT)
        self.assertIn("farm", jobs)
        self.assertEqual({jobs[n].goal for n in jobs if n.startswith("mine")}, set(DEFAULT.policy["mine"]["wants"]))
        text = advice.question(jobs, DEFAULT, dict(coal=500), {"mining room": dict(coal=24)}, {"mine coal": [-3, 0]}, {"farm": 2}, "day", 5)
        for part in ("food (none)", "In the mining room: 24 coal", "changed our store by -3, +0", "The last 2 tries came to nothing", "5 places free"):
            self.assertIn(part, text)
        self.assertIn("coal", text.split("Enough of: ")[1].split("\n")[0])

    def test_the_diary_keeps_the_last_results(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "diary.json"
            diary = Diary(path)
            for n in range(6):
                diary.result("mine coal", n)
            self.assertEqual(Diary(path).results["mine coal"], [2, 3, 4, 5])
