"""Select the configured chat provider or use local replies."""
import re
import threading
import time
from collections import OrderedDict

from coco.web.groq_chat import GroqReplies

_provider = None


def configure():
    global _provider
    _provider = GroqReplies.from_settings()


_topics = OrderedDict()
_lock = threading.Lock()


def previous_topic(session):
    with _lock:
        entry = _topics.get(session)
        return entry[1] if entry and time.monotonic() - entry[0] < 600 else None


def reply(*, message, name, system_prompt, tasks, session=None):
    if _provider is not None:
        return _provider.reply(message, name, system_prompt, tasks, session)
    text = message.casefold().replace("’", "'").strip()
    previous = previous_topic(session) if session else None
    topic = "chat"
    if re.search(r"\b(unsafe|someone hurt me|being hurt|want to hurt myself)\b", text):
        answer = "I'm glad you told me. Can you go to a grown-up you trust and tell them what’s happening? They can help you right now."
    elif re.search(r"\b(not happy|sad|lonely|upset|left out|miss my|nobody played)\b", text) and not re.search(r"\b(not|no longer) (sad|lonely|upset)\b", text):
        topic = "comfort"
        answer = f"That sounds hard, {name}. Want to tell me what happened, or would a little distraction feel better?"
    elif re.search(r"\b(scared|afraid|worried|nervous|frustrated|angry|mad|too hard|stuck)\b", text):
        topic = "comfort"
        answer = "That sounds like a lot. We can pause for a bit. Want to talk about the tricky part?"
    elif re.search(r"\b(tired|sleepy|need a break|don't want to|do not want to)\b", text):
        topic = "rest"
        answer = "We can slow down. Want to stretch your fingers like a waking-up cat, or have a quiet moment?"
    elif re.search(r"\b(task|tasks|to-do|to do next|do next|my list)\b", text):
        pending = [t["title"] for t in tasks if not t["done"]]
        if pending:
            answer = f'On your list is “{pending[0]}”. Want to try just the first little bit?'
        elif tasks:
            answer = f"You finished all your tasks, {name}! Which bit felt best?"
        else:
            answer = "Your list is clear today. What would you like to explore?"
    elif re.search(r"\b(happy|excited|proud|i did it|i made|i won|i finished)\b", text):
        topic = "celebrate"
        answer = f"That sounds worth celebrating, {name}! What was your favorite part?"
    elif re.search(r"\b(joke|distraction|funny)\b", text):
        topic = "play"
        answer = "What do clouds wear under their raincoats? Thunderwear!"
    elif re.search(r"\b(play|game|bored|story)\b", text):
        topic = "story"
        answer = "Let’s make up a tiny story. A mouse finds a door in a teacup. What do you think is behind it?"
    elif re.search(r"\b(thanks|thank you)\b", text):
        answer = f"You're welcome, {name}."
    elif previous == "comfort":
        topic = "listening"
        answer = "Thanks for telling me a little more. Do you want someone to listen, or would you like to think of something to try together?"
    elif previous == "story":
        topic = "play"
        answer = "Let’s put that in our story! The mouse peeks around the little door. What does it hear?"
    elif previous == "celebrate":
        answer = "That’s a lovely detail to remember. Want to share it with someone at home too?"
    elif re.match(r"^(hi|hey|hello|hiya)\b", text):
        answer = f"Hi {name}! What kind of day has it been for you?"
    elif previous in ("chat", "listening"):
        answer = "What stands out most to you about that?"
    else:
        answer = f"Tell me a little more, {name}. What would you like me to know?"
    if session:
        with _lock:
            _topics[session] = (time.monotonic(), topic)
            _topics.move_to_end(session)
            if len(_topics) > 128:
                _topics.popitem(last=False)
    return answer
