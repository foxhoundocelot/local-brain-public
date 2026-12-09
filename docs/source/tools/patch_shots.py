"""Paint over the real hub hostname in the demo panel shots and write safe copies to docs/images."""
from PIL import Image, ImageDraw, ImageFont
import os

SRC = r"D:\LB-Brief-Build\shots"
DST = r"D:\LB-Brief-Build\docs\images"
try:
    F = ImageFont.truetype(r"C:\Windows\Fonts\segoeui.ttf", 12)
    F13 = ImageFont.truetype(r"C:\Windows\Fonts\segoeui.ttf", 13)
except OSError:
    F = F13 = ImageFont.load_default()


def cover(d, img, box, text, font, at=None):
    bg = img.getpixel((box[0] - 2, box[1] + 2))
    d.rectangle(box, fill=bg)
    if text:
        d.text(at or (box[0], box[1]), text, fill=(200, 200, 210), font=font)


for name in ["panel-home", "panel-chat", "panel-status", "panel-services", "panel-board-rooms"]:
    img = Image.open(os.path.join(SRC, name + ".png")).convert("RGB")
    d = ImageDraw.Draw(img)
    if name in ("panel-home", "panel-chat", "panel-status"):
        cover(d, img, (127, 278, 240, 294), "Hub · HUB-PC", F, (128, 278))
    if name == "panel-status":
        cover(d, img, (292, 466, 410, 483), "HUB-PC", F13, (293, 466))
    img.save(os.path.join(DST, name + ".png"))
    print("ok", name)
