"""Pixel art for Coco's monochrome 128×64 face."""
from functools import lru_cache


DEMO = ("blink", "listening", "thinking", "speaking", "talk:happy", "sad",
        "angry", "surprised", "curious", "talk:heart", "talk:star", "sleepy")


@lru_cache(maxsize=256)
def _frame(pose, phase, blink, height):
    from PIL import Image, ImageDraw
    image = Image.new("1", (128, 64))
    d = ImageDraw.Draw(image)
    talking = pose.startswith("talk:") or pose == "speaking"
    mood = pose.removeprefix("talk:")
    bounce = int(mood in ("happy", "proud", "star") and phase in (1, 2))
    for x, direction in ((37, 1), (91, -1)):
        y = 28 - bounce
        if blink or mood == "sleepy" or (mood == "blink" and phase in (3,4)):
            d.arc((x-12,y-7,x+12,y+6), 10, 170, fill=1, width=4)
        elif mood in ("happy", "proud", "star"):
            d.arc((x-13,y-9,x+13,y+13), 190, 350, fill=1, width=5)
        else:
            raised = 4 if mood == "curious" and direction == -1 else 0
            d.rounded_rectangle((x-12,y-11-raised,x+12,y+10),radius=8,fill=1)
            gaze = 4 if mood in ("thinking","listening") else (1 if phase < 4 else -1)
            d.ellipse((x-5+gaze,y-7-raised,x+5+gaze,y+6-raised),fill=0)
            d.point((x-2+gaze,y-4-raised),fill=1)
        if mood in ("sad","heart","angry"):
            tilt = 5 if mood == "angry" else -5
            d.line((x-11*direction,12-tilt,x+10*direction,12+tilt),fill=1,width=3)
        if mood in ("proud","happy","star"):
            d.line((x-7,y+13,x-3,y+10),fill=1,width=2)
            d.line((x,y+13,x+4,y+10),fill=1,width=2)
    if talking and phase in (1,2,3,5,6):
        depth = (0,5,10,7,0,5,8,0)[phase]
        d.ellipse((53,43,75,45+depth),outline=1,width=3)
    elif mood == "surprised":
        d.ellipse((57,41,71,55),outline=1,width=3)
    elif mood in ("sad","angry"):
        d.arc((50,46,78,62),195,345,fill=1,width=3)
    elif mood in ("thinking","listening","sleepy"):
        d.line((58,48,70,47),fill=1,width=3)
    else:
        d.arc((48,34-bounce,80,52-bounce),10,170,fill=1,width=3)
    if mood == "thinking":
        for j in range(1+phase//3):
            d.ellipse((100+j*8,4,103+j*8,7),fill=1)
    elif mood == "listening":
        for j in range(1+phase//3):
            d.arc((100-j*3,16-j*3,113+j*4,38+j*3),285,75,fill=1,width=2)
    elif mood == "heart":
        d.polygon([(109,9),(113,5),(117,6),(119,10),(118,13),(109,21),(100,13),
                   (99,10),(101,6),(105,5)],fill=1)
    elif mood == "star":
        d.polygon([(112,3),(115,9),(122,10),(117,15),(118,22),(112,18),
                   (106,22),(107,15),(102,10),(109,9)],fill=1)
    elif mood == "proud":
        d.line((53,12,50,4,59,8,64,2,69,8,78,4,75,12,53,12),fill=1,width=2)
    elif mood == "sad":
        y = 38 + phase//2
        d.polygon([(100,y),(97,y+5),(100,y+7),(103,y+5)],fill=1)
    elif mood == "angry":
        d.line((108,5,111,8,115,5),fill=1,width=2)
        d.line((112,10,115,13),fill=1,width=2)
    elif mood == "sleepy":
        d.text((103,3-phase//3),"z",fill=1)
    elif mood == "curious":
        d.arc((81,6,101,16),195,330,fill=1,width=2)
    return image if height == 64 else image.resize((128,32),Image.Resampling.NEAREST)


def render_face(pose, tick, height=64):
    return _frame(pose, tick % 8, tick % 34 in (32,33), height)
