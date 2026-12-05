"""Check the fixed G05 replay logs, APK identity, and independent MP4 decode."""
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys


HERE = Path(__file__).resolve().parent
COUNTS = {"camera": 36, "video": 48, "seek": 24, "pressure": 45}
WIDTH, HEIGHT = 320, 240
FRAME_BYTES = WIDTH * HEIGHT * 3


def require(condition, message):
    if not condition:
        raise ValueError(message)


def run(*args):
    return subprocess.run(args, capture_output=True, check=True, timeout=30).stdout


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def pixel(raw, frame, x, y):
    index = frame * FRAME_BYTES + (y * WIDTH + x) * 3
    return tuple(raw[index:index + 3])


def verify(folder):
    log = (folder / "g05-logcat.txt").read_text(encoding="utf-8-sig")
    device = (folder / "device.txt").read_text(encoding="utf-8-sig")
    require("ro.kernel.qemu=1" in device, "emulator identity missing")
    require(" E AndroidRuntime:" not in log and not re.search(r"event=\w*(?:failed|timeout)", log),
            "unexpected Android or pipeline failure")
    apk_sha = digest(folder / "media-dual-debug.apk")
    require(apk_sha == (folder / "installed-apk-sha256.txt").read_text().split()[0],
            "installed APK differs from the captured APK")

    def events(event, mode):
        return re.findall(rf"event={event} mode={mode} generation=\d+ (.*)", log)

    def event(event_name, mode):
        rows = events(event_name, mode)
        require(len(rows) == 1, f"expected one {event_name} for {mode}")
        return rows[0]

    def rgba(mode):
        values = tuple(map(int, event("preview_sample", mode).removeprefix("rgba=").split(",")))
        require(len(values) == 4 and values[3] == 255, f"preview pixel: {mode}")
        return values

    for mode in ("camera", "video"):
        read = f"read-{mode}"
        count = COUNTS[mode]
        require(event("decoder_eos", read) == f"frames={count}", f"Android readback EOS: {mode}")
        require(event("input_stopped", read).endswith(f"source_frames={count} preview_frames={count}"),
                f"Android readback preview: {mode}")
        r, g, b, _ = rgba(read)
        require(r > 180 and g < 40 and b > 180, f"Android readback marker: {mode}")
        require(not events("frame_encoded", read), f"readback must not encode: {mode}")
    require("orientation=90" in event("camera_input", "camera"), "virtual camera orientation")
    texture = event("source_frame", "camera")
    require("dataspace=0" in texture and "transform=[0.0, -1.0" in texture,
            "virtual camera expected rotation and unspecified dataspace")
    r, g, b, _ = rgba("video")
    require(r < 45 and g < 45 and b > 170, "video preview effect")
    video_input = event("decoder_input", "video")
    require("display-width=318" in video_input and "display-height=238" in video_input, "AVC cropped size")
    require("dataspace=281346048" in event("source_frame", "video"), "video input dataspace")
    require(event("decoder_input", "seek").startswith("selected_us=1000000 "), "seek did not land on keyframe")
    require("event=preview_switch enabled=false" in log, "preview was not disabled")
    stops = dict(re.findall(r"(\w+)=([^ ]+)", event("input_stopped", "camera")))
    require(int(stops["preview_frames"]) > COUNTS["camera"], "camera preview did not continue after recording")
    require(event("input_stopped", "video").endswith("source_frames=48 preview_frames=48"), "video preview count")
    require(event("input_stopped", "seek").endswith("source_frames=24 preview_frames=0"), "seek preview count")
    require(event("input_stopped", "pressure").endswith("source_frames=48 preview_frames=48"), "pressure preview count")
    require([int(row.split("=")[1]) for row in events("backpressure_drop", "pressure")]
            == [41_666_000, 83_333_000, 125_000_000], "pressure drops differ from the injected drain window")

    recordings = {}
    for mode, count in COUNTS.items():
        path = folder / f"{mode}.mp4"
        expected_drops = 3 if mode == "pressure" else 0
        final = event("recording_finalized", mode)
        require(final.endswith(f"frames={count} encoder_eos=true dropped={expected_drops} rejected_timestamps=0"),
                f"unverified recording EOS: {mode}")
        encoded = [re.fullmatch(r"marker=(\d+) pts_us=(\d+) source_ns=(\d+) preview=(true|false)", row)
                   for row in events("frame_encoded", mode)]
        require(len(encoded) == count and all(encoded), f"encoder trace: {mode}")
        logged_pts = [int(row[2]) for row in encoded]
        source_ns = [int(row[3]) for row in encoded]
        require(logged_pts == [(ns - source_ns[0]) // 1000 for ns in source_ns], f"source clock to PTS: {mode}")
        expect_preview = "false" if mode == "seek" else "true"
        require(all(row[4] == expect_preview for row in encoded), f"encoder and preview independence: {mode}")
        if mode == "pressure":
            require(logged_pts[:2] == [0, 166_666], "encoder compressed the dropped time interval")

        probe = json.loads(run("ffprobe", "-v", "error", "-select_streams", "v:0", "-show_streams",
                               "-show_packets", "-of", "json", str(path)))
        stream, = probe["streams"]
        require((stream["codec_name"], stream["width"], stream["height"]) == ("h264", WIDTH, HEIGHT),
                f"unexpected output format: {mode}")
        require((stream["color_space"], stream["color_transfer"], stream["color_range"]) == ("bt709", "bt709", "tv"),
                f"unexpected SDR output tags: {mode}")
        tick_us = Fraction(stream["time_base"]) * 1_000_000
        timestamps = [int(packet["pts"]) * tick_us for packet in probe["packets"]]
        require(len(timestamps) == count and timestamps[0] == 0
                and all(a < b for a, b in zip(timestamps, timestamps[1:])), f"container PTS: {mode}")
        require(all(abs(a - b) <= tick_us for a, b in zip(timestamps, logged_pts)), f"muxed PTS drift: {mode}")

        raw = run("ffmpeg", "-v", "error", "-xerror", "-i", str(path), "-pix_fmt", "rgb24",
                  "-fps_mode", "passthrough", "-f", "rawvideo", "-")
        require(len(raw) == count * FRAME_BYTES, f"FFmpeg decode frame count: {mode}")
        for i, row in enumerate(encoded):
            r, g, b = pixel(raw, i, 15, 222)
            require(r > 180 and g < 40 and b > 180, f"frame sync color: {mode}/{i}")
            marker = sum((pixel(raw, i, int((0.12 + (bit + 0.5) * 0.11) * WIDTH), 222)[0] > 127) << bit
                         for bit in range(8))
            require(marker == i == int(row[1]), f"encoded ID: {mode}/{i}")
            left = pixel(raw, i, 80, 120)
            right = pixel(raw, i, 240, 120)
            if mode == "camera":
                if i == 0:
                    require(max(abs(a - b) for a, b in zip(left, rgba("camera"))) <= 30,
                            "camera preview and decoded color differ")
                continue
            if source_ns[i] < 1_000_000_000:
                require(left[2] > 170 and max(left[:2]) < 50 and right[0] > 170 and max(right[1:]) < 50,
                        f"first fixture color phase: {mode}/{i}")
            else:
                require(left[1] > 170 and max(left[0], left[2]) < 50
                        and min(right[1:]) > 170 and right[0] < 50, f"second fixture color phase: {mode}/{i}")
        recordings[mode] = {
            "sha256": digest(path), "frames": count, "encoder_eos": True, "dropped": expected_drops,
            "first_pts_us": logged_pts[0], "last_pts_us": logged_pts[-1],
            "first_left_rgb": pixel(raw, 0, 80, 120), "first_right_rgb": pixel(raw, 0, 240, 120),
        }

    root = HERE.parent
    sources = [root / "settings.gradle", root / "build.gradle", HERE / "build.gradle", *sorted(
        path for path in (HERE / "src/main").rglob("*") if path.is_file())]
    return {
        "status": "PASS", "scope": "fixed Android emulator replay and host MP4 decode",
        "working_tree_base": (folder / "source-base.txt").read_text().strip(),
        "sources": {path.relative_to(root).as_posix(): digest(path) for path in sources},
        "device": device.splitlines(), "renderer": log.split("event=renderer ", 1)[1].splitlines()[0],
        "apk_sha256": apk_sha, "log_sha256": digest(folder / "g05-logcat.txt"),
        "camera_preview_frames": int(stops["preview_frames"]),
        "android_readback_frames": {"camera": 36, "video": 48},
        "recordings": recordings,
    }


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python verify-g05.py EVIDENCE_DIR")
    evidence = Path(sys.argv[1])
    result = json.dumps(verify(evidence), indent=2) + "\n"
    (evidence / "g05-acceptance.json").write_text(result, encoding="utf-8")
    print(result, end="")
