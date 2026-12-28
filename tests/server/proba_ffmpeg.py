"""Kompresija snimka pravim ``ffmpeg``-om (ADR-061). Pokreće je posao „server“ na GitHub-u u kontejneru servera, a i
``test_video.py`` na računaru koji ima ``ffmpeg``. Greška = izlazni kod različit od nule."""

import json
import subprocess
import tempfile
from pathlib import Path

from reklamacije.apps.server.video import command, ffmpeg

tool = ffmpeg()
assert tool, "ffmpeg nije instaliran"


def info(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_name,width,height,r_frame_rate:format=duration:"
                          "format_tags", "-of", "json", str(path)], check=True, capture_output=True).stdout
    return json.loads(out)


# mesto (Android i iPhone), vreme, uređaj – sve mora da ostane i posle kompresije
TAGS = [x for tag in ("location=+44.8+20.4/", "com.apple.quicktime.location.ISO6709=+44.8000+020.4000/",
                      "creation_time=2026-12-28T10:00:00.000000Z", "com.apple.quicktime.model=Proba telefon",
                      "com.apple.quicktime.creationdate=2026-12-28T11:00:00+0100") for x in ("-metadata", tag)]

with tempfile.TemporaryDirectory() as tmp:
    for size, name, kind, args, wanted in (
            ("2160x3840", "uspravan.mov", "video/quicktime", ["-c:v", "libx265", "-pix_fmt", "yuv420p10le"], {1080: (1080, 1920), 720: (720, 1280)}),
            ("1920x1080", "polozen.mp4", "video/mp4", ["-c:v", "libx264"], {1080: (1920, 1080), 720: (1280, 720)}),
            ("426x240", "mali.webm", "video/webm", ["-c:v", "libvpx", "-c:a", "libopus"], {1080: (426, 240), 720: (426, 240)})):
        source = Path(tmp) / name
        subprocess.run([tool, "-nostdin", "-loglevel", "error", "-f", "lavfi", "-i", f"testsrc2=size={size}:rate=60:duration=1",
                        "-f", "lavfi", "-i", "sine=duration=1", *args, *TAGS, *(["-movflags", "use_metadata_tags"] if kind != "video/webm" else []),
                        str(source)], check=True)
        for height, expected in wanted.items():
            target = Path(tmp) / f"{name}-{height}.izlaz"
            subprocess.run(command(tool, source, target, height, kind), check=True)
            data = target.read_bytes()
            assert 0 < data.find(b"moov") < data.find(b"mdat"), "snimak ne može da se pušta pre kraja preuzimanja"
            d = info(target)
            before, after = info(source)["format"]["tags"], d["format"].get("tags", {})
            for wanted_value in ("+44.8", "2026-12-28T10:00:00", "Proba telefon", "2026-12-28T11:00:00+0100"):
                assert any(wanted_value in v for v in before.values()), ("proba nema podatak", wanted_value, before)
                assert any(wanted_value in v for v in after.values()), ("izgubljen podatak o snimanju", wanted_value, after)
            video, audio = (next(s for s in d["streams"] if s["codec_name"] == c) for c in ("h264", "aac"))
            assert (video["width"], video["height"]) == expected, (name, height, video)
            n, m = map(int, video["r_frame_rate"].split("/"))
            assert n / m <= 30.01 and audio and abs(float(d["format"]["duration"]) - 1) < 0.3, d
            print(f"{name}: {source.stat().st_size // 1024} KB → {height}p {len(data) // 1024} KB")
print("kompresija snimaka u redu")
