# /// script
# requires-python = ">=3.10"
# ///
import json
import subprocess
import sys
from pathlib import Path


def duration(video: Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)],
        capture_output=True, text=True, check=True,
    )
    return float(out.stdout.strip())


def main() -> None:
    if len(sys.argv) != 3:
        sys.exit("usage: frames.py <video> <out_dir>")
    video, out_dir = Path(sys.argv[1]), Path(sys.argv[2])
    out_dir.mkdir(parents=True, exist_ok=True)
    length = duration(video)
    marks = [("0s", 0.0), ("1s", 1.0), ("3s", 3.0), ("6s", 6.0)]
    marks += [(f"p{p}", length * p / 100) for p in (25, 50, 75, 95)]
    seen = {}
    for label, t in marks:
        if t < length:
            seen.setdefault(round(t, 3), label)
    frames = []
    for t, label in sorted(seen.items()):
        path = out_dir / f"{video.stem}_{label}.png"
        subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.3f}", "-i", str(video), "-frames:v", "1", str(path)],
            check=True,
        )
        frames.append({"label": label, "t": t, "path": str(path)})
    print(json.dumps({"video": str(video), "duration": round(length, 3), "frames": frames}, indent=1))


if __name__ == "__main__":
    main()
