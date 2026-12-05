"""Check the fixed G05 replay logs, APK identity, and independent MP4 decode."""
import argparse
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import re
import subprocess
from g05_build_receipt import check_receipt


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


THREADTIME = re.compile(
    r"^\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d+\s+(\d+)\s+(\d+)\s+([VDIWEF])\s+G05Media\s*:\s+event=(\w+)(?: (.*))?$"
)
SCOPED = {
    "camera_input", "decoder_input", "decoder_eos", "input_stopped", "preview_sample",
    "source_frame", "recording_finalized", "frame_encoded", "backpressure_drop", "timestamp_rejected",
}
MODES = {*COUNTS, "read-camera", "read-video"}


def session_log(log):
    """Admit one captured G05 owner and one generation of each replay mode."""
    renderer = None
    owner = None
    rows = {}
    generations = {}
    for index, line in enumerate(log.splitlines()):
        if "G05Media" not in line or "event=" not in line:
            continue
        record = THREADTIME.fullmatch(line)
        require(record is not None, "expected logcat -v threadtime for all G05 rows")
        pid, tid, priority, name, payload = record.groups()
        if name == "renderer":
            require(renderer is None and priority == "I", "expected one G05 renderer owner")
            owner = (pid, tid)
            renderer = payload
        elif name in SCOPED:
            require(owner == (pid, tid) and priority == "I", "G05 row belongs to a different owner process/thread")
            match = re.fullmatch(r"mode=(\S+) generation=([1-9]\d*) (.+)", payload or "")
            require(match is not None and match[1] in MODES, f"bad G05 session on {name}")
            mode, generation, details = match.groups()
            require(generations.setdefault(mode, generation) == generation, f"mixed G05 generations: {mode}")
            rows.setdefault((name, mode), []).append((index, details))
    require(renderer and owner, "missing G05 renderer identity")
    require(set(generations) == MODES and len(set(generations.values())) == len(MODES),
            "missing G05 mode or reused generation")
    # Recording closure and all of its claimed frames belong to one lifecycle.
    intervals = []
    for mode in MODES:
        mode_lines = sorted(index for (name, m), values in rows.items() if m == mode for index, _ in values)
        stopped = rows.get(("input_stopped", mode), [])
        require(len(stopped) == 1 and stopped[0][0] == mode_lines[-1],
                f"G05 lifecycle must end at input_stopped: {mode}")
        intervals.append((mode_lines[0], mode_lines[-1], int(generations[mode])))
        if mode in COUNTS:
            finalized = rows.get(("recording_finalized", mode), [])
            require(len(finalized) == 1 and all(i < finalized[0][0] for i, _ in rows.get(("frame_encoded", mode), [])),
                    f"G05 recording ended before encoded frames: {mode}")
    ordered = sorted(intervals)
    require(all(last < following and generation < next_generation
                for (_, last, generation), (following, _, next_generation) in zip(ordered, ordered[1:])),
            "G05 generations overlap or run out of order")
    return rows, renderer, {"pid": int(owner[0]), "tid": int(owner[1]),
                            "generations": {m: int(g) for m, g in generations.items()}}



def verify(folder, historical=False):
    log = (folder / "g05-logcat.txt").read_text(encoding="utf-8-sig")
    device = (folder / "device.txt").read_text(encoding="utf-8-sig")
    require("ro.kernel.qemu=1" in device, "emulator identity missing")
    require(" E AndroidRuntime:" not in log and not re.search(r"event=\w*(?:failed|timeout)", log),
            "unexpected Android or pipeline failure")
    build = check_receipt(folder, historical=historical)
    rows, renderer, sessions = session_log(log)

    def events(event, mode):
        return [details for _, details in rows.get((event, mode), [])]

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
        require(final.startswith(f"file={mode}.mp4 ") and final.endswith(f"frames={count} encoder_eos=true dropped={expected_drops} rejected_timestamps=0"),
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

    return {
        "status": "PASS",
        "scope": ("historical" if historical else "current checkout") + " fixed Android emulator replay and host MP4 decode",
        "source_commit": build["source_commit"], "source_tree": build["source_tree"],
        "sources": build["sources"], "build_receipt_sha256": digest(folder / "g05-build.json"),
        "device": device.splitlines(), "renderer": renderer, "sessions": sessions,
        "apk_sha256": build["apk_sha256"], "log_sha256": digest(folder / "g05-logcat.txt"),
        "camera_preview_frames": int(stops["preview_frames"]),
        "android_readback_frames": {"camera": 36, "video": 48},
        "recordings": recordings,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("--historical", action="store_true", help="explicitly verify a different built commit; never claims current")
    args = parser.parse_args()
    result = json.dumps(verify(args.evidence, historical=args.historical), indent=2) + "\n"
    (args.evidence / "g05-acceptance.json").write_text(result, encoding="utf-8")
    print(result, end="")
