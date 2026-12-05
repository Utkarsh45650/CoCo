import io
import json
import os
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from coco.web import store
from coco.web.server import application
from coco.web.pairing import SpokenChallenge
from coco.audio.speaker import Speaker
import subprocess

class FamilyFlow(unittest.TestCase):
    def setUp(self):
        greeting = patch("coco.web.voice.welcome")
        self.welcome = greeting.start()
        self.addCleanup(greeting.stop)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        env = patch.dict(os.environ, {"COCO_DB":str(Path(temp.name)/"family.db")})
        env.start()
        self.addCleanup(env.stop)
        store.initialize()
        self.cookie = ""
        self.creds = {"name":"Family","password":"sample parent password"}
        self.child = {"name":"Jo","password":"sample child password"}
        self.request("register", self.creds)
        self.parent_cookie = self.cookie
        self.child_id = self.request("children", self.child)["id"]

    def request(self, route, data=None, status=200, deferred=False):
        response = {}
        def start(code, headers):
            response["status"] = int(code.split()[0])
            for key, value in headers:
                if key == "Set-Cookie":
                    self.cookie = value.split(";")[0]
        raw = data if isinstance(data,bytes) else json.dumps(data).encode()
        body = b"".join(application({"PATH_INFO":"/api/"+route, "QUERY_STRING":"",
             "REQUEST_METHOD":"GET" if data is None else "POST","HTTP_COOKIE":self.cookie,
             "wsgi.url_scheme":"http","CONTENT_TYPE":"application/octet-stream" if isinstance(data,bytes) else "application/json",
             "HTTP_X_COCO_PLAYBACK":"deferred" if deferred else "",
             "CONTENT_LENGTH":str(len(raw)),"wsgi.input":io.BytesIO(raw)},start))
        self.assertEqual(response["status"],status,body)
        return json.loads(body)

    def login_child(self):
        self.request("login",dict(self.child,role="child"))

    def test_timer_and_progress(self):
        from coco.web import replies
        today = date.today().isoformat()
        for title in ("Reading","Drawing"):
            self.request("tasks", dict(child=self.child_id,title=title,day=today))
        first, second = self.request("dashboard")["children"][0]["tasks"]
        self.login_child()
        with patch("coco.web.progress.time") as clock:
            from datetime import datetime
            noon = int(datetime.combine(date.today(),datetime.min.time()).timestamp()) + 43200
            clock.time.return_value = noon
            self.request("timer",dict(task=first["id"],running=True))
            clock.time.return_value += 60
            self.request("timer",dict(task=first["id"],running=True))
            self.request("timer",dict(task=second["id"],running=True))
            clock.time.return_value += 30
            self.request("done",dict(task=second["id"],done=True))
        stats=self.request("dashboard")["children"][0]["progress"]
        self.assertEqual(stats["tasks"],{"Reading":60,"Drawing":30})
        self.assertEqual(stats["days"][-1]["seconds"],90)
        self.assertEqual(len(stats["days"]),7)
        self.assertIsNone(stats["active"])
        self.request("oled",{},403)
        self.assertIn("sounds hard",replies.reply(message="I'm sad",name="Jo",tasks=[first],system_prompt="",session="example"))
        self.assertIn("telling me",replies.reply(message="My friend moved",name="Jo",tasks=[],system_prompt="",session="example"))

    def test_parent_volume_control(self):
        with patch("coco.web.server.speaker_volume", return_value={"percent":46,"muted":False}) as volume:
            self.assertEqual(self.request("volume")["percent"], 46)
            self.request("volume", {"percent":0})
            volume.assert_called_with(0)
            self.request("volume", {"percent":101}, 400)
            self.request("volume", {"percent":True}, 400)
            self.login_child()
            self.request("volume", {"percent":50}, 403)
            self.request("volume", status=403)
            self.assertEqual(volume.call_count, 2)

    def test_roles_tasks_and_activity(self):
        self.request("register", self.creds,409)
        self.request("login",dict(self.child,role="parent"),401)
        sibling = self.request("children",{"name":"Sam","password":"another password"})["id"]
        for child in (self.child_id,sibling):
            self.request("tasks",dict(child=child,title="Read",day=date.today().isoformat()))
        parent = self.request("dashboard")
        own, other = [c["tasks"][0]["id"] for c in parent["children"]]
        self.login_child()
        self.welcome.assert_called_once_with("Jo")
        self.request("children", self.child,403)
        self.request("settings",{},403)
        self.request("done",dict(task=other,child=sibling,done=True),404)
        self.request("done",dict(task=own,done=True))
        self.request("logout",{})
        self.request("dashboard",status=401)
        self.cookie = self.parent_cookie
        view = self.request("dashboard")["children"][0]
        self.assertTrue(view["tasks"][0]["done"])
        self.assertIn("Finished · Read",[e["detail"] for e in view["events"]])

    def test_revocation_and_voice_policy(self):
        options = dict(child=self.child_id,voice=False,paused=False,prompt="Be brief.")
        self.request("settings",options)
        self.login_child()
        self.welcome.assert_not_called()
        self.assertNotIn("prompt",self.request("dashboard")["children"][0])
        self.request("audio",bytes(64),403)
        with patch("coco.web.voice.speak") as speak:
            answer=self.request("chat",{"message":"Hello"})
            self.assertIn("Jo",answer["reply"])
            speak.assert_not_called()
        child_cookie=self.cookie
        self.cookie=self.parent_cookie
        self.request("settings",dict(options,paused=True,password="new child password"))
        self.cookie=child_cookie
        self.request("dashboard",status=401)
        self.request("login",dict(self.child,role="child"),401)
        self.cookie=self.parent_cookie
        self.request("settings",options)
        self.request("login",dict(self.child,role="child",password="new child password"))

    def test_spoken_setup_code(self):
        pairing = SpokenChallenge()
        handle, code = pairing.issue()
        self.assertIsNone(pairing.issue())
        self.assertFalse(pairing.verify("different phone", code))
        self.assertTrue(pairing.verify(handle, code))
        self.assertFalse(pairing.verify(handle, code))
        with patch("coco.web.pairing.time.monotonic", return_value=pairing.created + 240):
            handle, code = pairing.issue()
            for _ in range(5):
                self.assertFalse(pairing.verify(handle, "wrong"))
            self.assertFalse(pairing.verify(handle, code))

    def test_voice_to_pi_contract(self):
        self.login_child()
        with patch("coco.web.voice.transcribe",return_value=("hello",False)) as hear, patch("coco.web.voice.speak") as say:
            result=self.request("audio",bytes(64))
            hear.assert_called_once_with(bytes(64))
            say.assert_called_once_with(result["reply"])
            self.assertTrue(result["played"])
        with patch("coco.web.voice.transcribe",return_value=("two apples",True)), patch("coco.web.replies.reply") as chat:
            self.assertEqual(self.request("audio",bytes(64)), {"review":True,"message":"two apples"})
            chat.assert_not_called()
        with patch("coco.web.voice.speak",side_effect=RuntimeError):
            self.assertFalse(self.request("chat",{"message":"hello"})["played"])

    def test_deferred_reply_is_formatted_and_spoken_once(self):
        self.login_child()
        with patch("coco.web.replies.reply", return_value="**Great** work! ⭐"), patch("coco.web.voice.speak") as say:
            result = self.request("chat", {"message":"I finished!"}, deferred=True)
            self.assertEqual(result["reply"], "Great work!")
            say.assert_not_called()
            self.request("play", {"ticket":result["ticket"]})
            say.assert_called_once_with("**Great** work! ⭐")
            self.request("play", {"ticket":result["ticket"]}, 409)

    def test_groq_emotion_reaches_only_the_display(self):
        from coco.web.groq_chat import GroqReplies
        from coco.web import voice
        self.login_child()
        client = GroqReplies("test")
        fields = {"speech": "It's okay to feel sad. [Emotion: caring]", "expression": "heart"}
        choice = {"finish_reason":"stop","message":{"content":json.dumps(fields)}}
        response = io.BytesIO(json.dumps({"choices":[choice]}).encode())
        with patch("coco.web.replies._provider", client), patch("coco.web.groq_chat.urlopen",return_value=response), \
                patch("coco.web.server.face.show_reply") as display, patch.object(voice.Speaker,"speak") as speaker:
            result = self.request("chat", {"message":"I feel sad"}, deferred=True)
            self.assertEqual(result["reply"], "It's okay to feel sad.")
            display.assert_called_once_with("heart")
            self.request("play", {"ticket":result["ticket"]})
            speaker.assert_called_once_with("It's okay to feel sad.", "heart")

    def test_output_detection_when_default_fails(self):
        devices = subprocess.CompletedProcess([],0,stdout="card 2: USB [USB Audio], device 0: USB Audio")
        with patch("coco.audio.speaker.shutil.which", return_value=None), patch("coco.audio.speaker.subprocess.run",
                   side_effect=[subprocess.CalledProcessError(1,"aplay"),devices,None]) as run:
            Speaker._play(Path("sample.wav"))
        self.assertEqual(run.call_args_list[0].args[0][3],"default")
        self.assertEqual(run.call_args_list[-1].args[0][3],"plughw:2,0")

    def test_selected_pipewire_output_is_used_first(self):
        with patch("coco.audio.speaker.shutil.which", return_value="/usr/bin/pw-play"), patch("coco.audio.speaker.subprocess.run") as run:
            Speaker._play(Path("sample.wav"))
        self.assertEqual(run.call_count, 1)
        self.assertEqual(run.call_args.args[0], ["pw-play", "sample.wav"])

