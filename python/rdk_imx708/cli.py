# SPDX-License-Identifier: GPL-2.0-only
"""rdk-imx708: check the camera, take a photo, move or focus the lens."""
import argparse
import time

from .camera import Camera


def main() -> None:
    ap = argparse.ArgumentParser(prog="rdk-imx708", description="Camera Module 3 on the RDK X5")
    ap.add_argument("--prefix", default="imx708_csi", help="shared memory name of the capture service")
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("info", help="what the service is delivering")
    p = sub.add_parser("photo", help="save a full-resolution JPEG")
    p.add_argument("path", nargs="?", default="photo.jpg")
    p.add_argument("--preview", action="store_true", help="save the small preview instead")
    l = sub.add_parser("lens", help="move the lens (0 far to 1023 near)")
    l.add_argument("pos", type=int)
    f = sub.add_parser("focus", help="autofocus on the middle of the view")
    f.add_argument("--full", action="store_true", help="full sweep instead of the quick climb")
    args = ap.parse_args()
    with Camera(args.prefix) as cam:
        if args.cmd in (None, "info"):
            s = cam.status()
            a = cam.frame("still")[0]["frame_id"]
            time.sleep(1.0)
            b = cam.frame("still")[0]["frame_id"]
            print(f"still {s['width']}x{s['height']}, preview {s['preview_width']}x{s['preview_height']}, "
                  f"{b - a} fps, lens at {s['focus_pos']} ({s['focus_min']} to {s['focus_max']})")
        elif args.cmd == "photo":
            print("saved", cam.save(args.path, "preview" if args.preview else "still"))
        elif args.cmd == "lens":
            cam.move_lens(args.pos)
            print("lens at", cam.lens)
        elif args.cmd == "focus":
            t = time.monotonic()
            pos = cam.autofocus() if args.full else cam.focus()
            print(f"focused at lens {pos} in {time.monotonic() - t:.1f} s")


if __name__ == "__main__":
    main()
