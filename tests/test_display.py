from contextlib import contextmanager
from importlib.util import find_spec
from unittest import TestCase, skipUnless
from unittest.mock import patch

from coco.audio.speaker import Speaker
from coco.display import OledFace, render_face, reply_parts, speaking_pose
from coco.faces import DEMO


class DisplayTests(TestCase):
    def test_display_symbols_are_removed_from_speech(self):
        self.assertEqual(reply_parts("**I’m here.** ❤️"), ("I’m here.", "heart"))
        self.assertEqual(reply_parts("You did it! ⭐"), ("You did it!", "star"))
        self.assertEqual(reply_parts("That was unfair! 😠"), ("That was unfair!", "angry"))
        self.assertEqual(speaking_pose("That sounds hard."), "sad")
    def test_builtin_replies_select_expressions(self):
        self.assertEqual(speaking_pose("Hi Jo! Welcome back."), "happy")
        self.assertEqual(speaking_pose("You finished all your tasks. Nice work!"), "proud")
        self.assertEqual(speaking_pose("Ready for your next task?"), "curious")
        self.assertEqual(speaking_pose("Your parent setup code is one."), "speaking")

    @skipUnless(find_spec("PIL"), "Pillow is installed with OLED support")
    def test_frames_are_distinct_and_animate(self):
        for height in (32, 64):
            frames = [render_face(p, 1, height) for p in
                      ("idle", "thinking", "happy", "curious", "speaking", "proud", "heart", "star")]
            self.assertTrue(all(f.size == (128, height) and f.mode == "1" for f in frames))
            self.assertEqual(len({f.tobytes() for f in frames}), len(frames))
            self.assertNotEqual(render_face("happy", 0, height).tobytes(), frames[2].tobytes())
            for pose in DEMO:
                frames = {render_face(pose,t,height).tobytes() for t in range(34)}
                self.assertGreater(len(frames),1,pose)

    def test_old_recording_cannot_end_new_listening_face(self):
        display = OledFace()
        with patch.object(display,"start"):
            display.microphone("one",True)
            display.microphone("two",True)
            display.microphone("one",False)
            self.assertEqual(display.listening[0],"two")
            display.microphone("two",False)
            self.assertIsNone(display.listening[0])

    def test_speech_poses_cover_synthesis_and_playback_and_reset_on_error(self):
        display = OledFace()
        observed = []
        @contextmanager
        def showing(pose):
            with display.showing(pose):
                observed.append(pose)
                yield
        speaker = Speaker("test-model")
        with patch.object(display, "start"), patch("coco.audio.speaker.face.showing", showing), \
                patch.object(speaker, "check_ready"), patch.object(speaker, "synthesize"), \
                patch.object(speaker, "_play", side_effect=RuntimeError("no speaker")):
            with self.assertRaises(RuntimeError):
                speaker.speak("Hi Jo!")
        self.assertEqual(observed, ["thinking", "talk:happy"])
        self.assertFalse(display.poses)
