#!/usr/bin/env python3
"""Render a local English walkthrough from checked browser evidence and metrics."""

import argparse
from dataclasses import dataclass, replace
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

from PIL import Image, ImageDraw, ImageFont, ImageOps


ROOT = Path(__file__).resolve().parents[1]
SIZE = (1920, 1080)
BACKGROUND = "#0a161c"
CARD = "#142831"
OUTLINE = "#31515d"
ACCENT = "#8ee0cf"
TITLE = "#f4fafb"
SECONDARY = "#bcced4"
LEFT = 110


@dataclass(frozen=True)
class Scene:
    heading: str
    caption: str
    screenshot: str | None
    seconds: int = 8
    crop: tuple[int, int, int, int] | None = None


SCENES = (
    Scene("Investigate a regression",
          "ReleaseCheck takes a CI failure and finds a matching public pytest issue.", "intro.jpg"),
    Scene("SIE selects the replay evidence",
          "SIE ranks #14591 first at 3.064. ReleaseCheck proposes its allowlisted replay for approval.",
          "approval.jpg", crop=(637, 208, 1474, 665)),
    Scene("Verify the version change",
          "The same fixture test exits 2 on pytest 9.1.0 and passes with exit 0 on 9.1.1.",
          "regression-verified.jpg"),
    Scene("Check the generated report",
          "Both versions produce a valid JUnit XML report. Quiet mode suppresses the generated path banner.",
          "quiet-xml-verified.jpg"),
    Scene("Compare the XML timings",
          "Default XML timing includes fixture setup. With call-only reporting, the test time rounds to zero.",
          "junit-duration-verified.jpg"),
    Scene("Block a command outside the allowlist",
          "ReleaseCheck rejects an arbitrary shell command before execution and records the refusal in the audit log.",
          "blocked.jpg"),
)


def locate_fonts() -> tuple[Path, Path]:
    locations = (
        (Path("/System/Library/Fonts/Supplemental"), "Arial.ttf", "Arial Bold.ttf"),
        (Path("/usr/share/fonts/truetype/dejavu"), "DejaVuSans.ttf", "DejaVuSans-Bold.ttf"),
    )
    for folder, regular, bold in locations:
        if (folder / regular).is_file() and (folder / bold).is_file():
            return folder / regular, folder / bold
    raise SystemExit("Install Arial on macOS or DejaVu Sans on Linux to render the captions.")


def draw_caption(draw: ImageDraw.ImageDraw, caption: str, font: ImageFont.FreeTypeFont) -> None:
    line = ""
    lines = []
    for word in caption.split():
        candidate = f"{line} {word}".strip()
        if line and font.getlength(candidate) > 1610:
            lines.append(line)
            line = word
        else:
            line = candidate
    lines.append(line)
    if len(lines) > 2:
        raise ValueError("Caption exceeds the available two lines")
    draw.rounded_rectangle((LEFT, 948, 1810, 1052), radius=15, fill=CARD)
    for index, text in enumerate(lines):
        y = 1000 + (index - (len(lines) - 1) / 2) * 37
        draw.text((960, y), text, font=font, fill=TITLE, anchor="mm")


def draw_results(draw: ImageDraw.ImageDraw, metrics: dict, bold: Path, regular: Path) -> None:
    small = ImageFont.truetype(str(regular), 32)
    heading = ImageFont.truetype(str(bold), 55)
    number = ImageFont.truetype(str(bold), 112)
    draw.text((LEFT, 145), "Replay and retrieval checks", font=heading, fill=TITLE)
    draw.text((LEFT, 230), "Local runs on three public pytest issues and six held-out queries",
              font=small, fill=SECONDARY)
    values = (
        (f"{metrics['verified_replays']}/{metrics['known_replays']}", "Cases verified"),
        (f"{metrics['checks_passed']}/{metrics['commands_executed']}", "Command checks passed"),
        (f"{metrics['lexical_top1_correct']}/{metrics['holdout_size']}", "Keyword matching · Top 1"),
        (f"{metrics['sie_top1_correct']}/{metrics['holdout_size']}", "Local SIE reranking · Top 1"),
    )
    for index, (value, label) in enumerate(values):
        x = LEFT + (index % 2) * 870
        y = 325 + (index // 2) * 280
        draw.rounded_rectangle((x, y, x + 830, y + 247), radius=18, fill=CARD, outline=OUTLINE, width=2)
        draw.text((x + 45, y + 31), value, font=number, fill=ACCENT)
        draw.text((x + 48, y + 177), label, font=small, fill=TITLE)


def render_frame(scene: Scene, metrics: dict, output: Path, regular: Path, bold: Path) -> None:
    frame = Image.new("RGB", SIZE, BACKGROUND)
    draw = ImageDraw.Draw(frame)
    brand = ImageFont.truetype(str(bold), 30)
    heading = ImageFont.truetype(str(bold), 39)
    caption = ImageFont.truetype(str(regular), 32)
    draw.text((LEFT, 43), "ReleaseCheck", font=brand, anchor="lm", fill=ACCENT)
    draw.line((330, 24, 330, 62), fill=OUTLINE, width=2)
    draw.text((358, 44), scene.heading, font=heading, anchor="lm", fill=TITLE)
    if scene.screenshot:
        with Image.open(ROOT / "evidence" / scene.screenshot) as source:
            screenshot = source.convert("RGB")
        if scene.crop:
            screenshot = screenshot.crop(scene.crop)
        screenshot = ImageOps.contain(screenshot, (1700, 844), Image.Resampling.LANCZOS)
        x = (SIZE[0] - screenshot.width) // 2
        y = 84 + (844 - screenshot.height) // 2
        draw.rectangle((x - 1, y - 1, x + screenshot.width, y + screenshot.height), outline=OUTLINE, width=2)
        frame.paste(screenshot, (x, y))
    else:
        draw_results(draw, metrics, bold, regular)
    draw_caption(draw, scene.caption, caption)
    frame.save(output)


def encode_scene(frame: Path, scene: Scene, folder: Path, index: int, voice: str | None) -> Path:
    output = folder / f"scene-{index}.mp4"
    args = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-loop", "1",
            "-framerate", "24", "-i", str(frame)]
    if voice:
        audio = folder / f"scene-{index}.aiff"
        speech = scene.caption.replace("SIE", "S I E").replace("pytest", "pie test").replace("JUnit", "J Unit")
        subprocess.run(["say", "-v", voice, "-r", "176", "-o", str(audio), speech], check=True)
        seconds = float(subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(audio)], text=True,
        ))
        tempo = max(1.0, seconds / (scene.seconds - 0.4))
        print(f"{scene.heading}: {seconds:.2f}s narration, playback tempo {tempo:.2f}", flush=True)
        filters = f"atempo={tempo:.3f},adelay=200:all=1,apad"
        args.extend(["-i", str(audio), "-af", filters, "-c:a", "aac", "-b:a", "128k", "-ar", "48000"])
    args.extend(["-t", str(scene.seconds), "-c:v", "libx264", "-preset", "fast", "-tune", "stillimage",
                 "-profile:v", "high", "-pix_fmt", "yuv420p", "-crf", "18", "-threads", "4", str(output)])
    subprocess.run(args, check=True)
    return output


def duration_caption(verification: dict) -> str:
    duration_case = next(case for case in verification["known_cases"] if str(case["expected"]) == "4483")
    first_total, first_call, second_total, second_call = (
        run["checks"]["case_seconds"] for run in duration_case["result"]["runs"]
    )
    if abs(first_total - second_total) < 0.05 and max(first_call, second_call) < 0.01:
        average_total = (first_total + second_total) / 2
        return f"Both versions reported about {average_total:.1f} seconds total. Call-only timing was near zero."
    return "Default XML timing includes fixture setup. Call-only timing measures the test body."


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--voice", help="Optional macOS say voice, such as Samantha")
    args = parser.parse_args()
    if not shutil.which("ffmpeg") or (args.voice and not all(shutil.which(tool) for tool in ("say", "ffprobe"))):
        raise SystemExit("Install FFmpeg and, for voiceover, use macOS say and ffprobe.")

    regular, bold = locate_fonts()
    evidence = ROOT / "evidence"
    verification = json.loads((evidence / "judge-verification.json").read_text(encoding="utf-8"))
    metrics = verification["metrics"]
    scenes = [replace(scene, caption=duration_caption(verification))
              if scene.screenshot == "junit-duration-verified.jpg" else scene for scene in SCENES]
    outcome = Scene(
        "Measured results",
        f"SIE ranked the correct case first for {metrics['sie_top1_correct']} of {metrics['holdout_size']} "
        f"held-out queries. Keyword matching did so for {metrics['lexical_top1_correct']}.",
        None,
    )
    output = evidence / "ReleaseCheck-walkthrough.mp4"
    with tempfile.TemporaryDirectory(prefix="releasecheck-walkthrough-") as temp:
        folder = Path(temp)
        segments = []
        for index, scene in enumerate((*scenes, outcome)):
            frame = folder / f"frame-{index}.png"
            render_frame(scene, metrics, frame, regular, bold)
            segments.append(encode_scene(frame, scene, folder, index, args.voice))

        playlist = folder / "scenes.txt"
        playlist.write_text("".join(f"file {segment.name}\n" for segment in segments), encoding="utf-8")
        assembled = folder / "walkthrough.mp4"
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-f", "concat",
                        "-i", str(playlist), "-c", "copy", "-movflags", "+faststart", str(assembled)], check=True)
        shutil.copyfile(assembled, output)
    print(output)


if __name__ == "__main__":
    main()
