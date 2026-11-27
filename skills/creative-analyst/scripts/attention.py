# /// script
# requires-python = ">=3.10"
# dependencies = [
#   "torch", "torchvision", "numpy", "scipy", "pillow", "boltons", "einops", "ftfy", "regex", "tqdm",
#   "clip @ git+https://github.com/openai/CLIP.git@d05afc436d78f1c48dc0dbf8e5980a9d471f35f6",
#   "deepgaze_pytorch @ git+https://github.com/matthias-k/DeepGaze.git@c7db17e2d1d7ea6468ffdee2cfaddf141095dcff",
# ]
# ///
import json
import sys
import urllib.request
from pathlib import Path

import numpy as np
import torch
from PIL import Image
from scipy.ndimage import zoom
from scipy.special import logsumexp

import deepgaze_pytorch

CENTERBIAS_URL = "https://github.com/matthias-k/DeepGaze/releases/download/v1.0.0/centerbias_mit1003.npy"
CACHE = Path.home() / ".cache" / "creative-analyst"
MAX_SIDE = 1024
# A phone about 6.9 cm wide held at 30 cm spans about 13.1 degrees of visual angle,
# so the full image width maps to 13.1 dva.
PHONE_WIDTH_DVA = 13.1
# Meta Reels and Stories: keep 14% top, 35% bottom, 6% each side free (Meta Ads Guide).
SAFE_916 = {"top": 0.14, "bottom": 0.35, "side": 0.06}


def centerbias(h: int, w: int) -> np.ndarray:
    path = CACHE / "centerbias_mit1003.npy"
    if not path.exists():
        CACHE.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        urllib.request.urlretrieve(CENTERBIAS_URL, tmp)
        tmp.replace(path)
    cb = np.load(path)
    cb = zoom(cb, (h / cb.shape[0], w / cb.shape[1]), order=0, mode="nearest")
    return cb - logsumexp(cb)


def unsafe_share(density: np.ndarray) -> dict:
    h, w = density.shape
    top, bottom, side = int(h * SAFE_916["top"]), int(h * (1 - SAFE_916["bottom"])), int(w * SAFE_916["side"])
    safe = density[top:bottom, side:w - side].sum()
    return {
        "top": round(float(density[:top].sum()), 3),
        "bottom": round(float(density[bottom:].sum()), 3),
        "sides": round(float(density[top:bottom].sum() - density[top:bottom, side:w - side].sum()), 3),
        "safe": round(float(safe), 3),
    }


def overlay(img: Image.Image, density: np.ndarray) -> Image.Image:
    d = density / density.max()
    heat = np.zeros((*d.shape, 4), dtype=np.uint8)
    heat[..., 0] = 255
    heat[..., 1] = (200 * (1 - d)).astype(np.uint8)
    heat[..., 3] = (190 * np.clip(d * 1.6, 0, 1)).astype(np.uint8)
    base = img.convert("RGBA")
    base = Image.blend(base, Image.new("RGBA", base.size, (0, 0, 0, 255)), 0.35)
    return Image.alpha_composite(base, Image.fromarray(heat, "RGBA")).convert("RGB")


def main() -> None:
    args = sys.argv[1:]
    head = None
    if args[:1] == ["--head"]:
        head, args = Path(args[1]), args[2:]
    if len(args) < 2:
        sys.exit("usage: attention.py [--head adapted_head.pth] <out_dir> <image> [image ...]")
    out_dir = Path(args[0])
    out_dir.mkdir(parents=True, exist_ok=True)
    torch.set_grad_enabled(False)
    model = deepgaze_pytorch.DeepGazeMSDB(pretrained=True)
    dataset = None
    if head:
        # An adapted head carries one extra dataset slot, which has to exist before its weights load.
        dataset = model.add_dataset()
        model.load_state_dict(torch.load(head, map_location="cpu", weights_only=True), strict=False)
    model.eval()
    results = []
    for n, src in enumerate(map(Path, args[1:]), 1):
        img = Image.open(src).convert("RGB")
        scale = min(1.0, MAX_SIDE / max(img.size))
        small = img.resize((round(img.width * scale), round(img.height * scale)), Image.LANCZOS)
        arr = np.asarray(small)
        image_t = torch.tensor(arr.transpose(2, 0, 1)[None].copy())
        cb_t = torch.tensor(centerbias(arr.shape[0], arr.shape[1])[None])
        log_density = model(image_t, cb_t, pixel_per_dva=small.width / PHONE_WIDTH_DVA, dataset=dataset)
        density = np.exp(log_density.squeeze().numpy())
        if density.ndim != 2:
            sys.exit(f"unexpected attention map shape {tuple(log_density.shape)} for {src}")
        density /= density.sum()
        full = np.asarray(Image.fromarray(density.astype(np.float32), "F").resize(img.size, Image.BILINEAR))
        full = full / full.sum()
        stem = f"{n:02d}_{src.stem}"
        heat_path = out_dir / f"{stem}_attention.png"
        overlay(img, full).save(heat_path)
        np.save(out_dir / f"{stem}_attention.npy", density.astype(np.float32))
        p = density[density > 0]
        # Normalised Shannon entropy of the map: 0 is one focal point, 1 is attention spread evenly.
        entropy = float(-(p * np.log(p)).sum() / np.log(density.size))
        row = {"image": str(src), "heatmap": str(heat_path), "map": str(out_dir / f"{stem}_attention.npy"),
               "size": list(img.size), "entropy": round(entropy, 4)}
        if abs(img.width / img.height / (9 / 16) - 1) <= 0.01:
            row["attention_share_916"] = unsafe_share(full)
            row["prior_share_916"] = unsafe_share(np.exp(centerbias(*full.shape)))
        results.append(row)
    print(json.dumps(results, indent=1))


if __name__ == "__main__":
    main()
