# SPDX-License-Identifier: GPL-2.0-only
# Copyright (C) 2026 QuantaByte Private Limited
"""Frames, photos and lens control for the imx708-csi capture service (layout: csi/imx708_csi_shm.h)."""
from __future__ import annotations

import mmap
import os
import struct
import time

import numpy as np

MAGIC, DATA_OFFSET, STREAMING = 0x49534349, 4096, 1
FRAME = struct.Struct("<8I4Q")  # magic version seq width height stride format data_size, frame_id timestamp arrival session
CONTROL = struct.Struct("<2IQ10I3Q2I")
FIELDS = ("magic", "version", "session", "state", "fps", "width", "height", "preview_width", "preview_height",
          "focus_min", "focus_max", "focus_pos", "focus_ack", "focus_settled_ns", "frames", "heartbeat_ns",
          "focus_req", "focus_req_seq")
FOCUS_REQ, FOCUS_REQ_SEQ = 80, 84  # byte offsets in the control block


class CameraError(RuntimeError):
    pass


def _map(path: str, write: bool = False) -> mmap.mmap:
    try:
        fd = os.open(path, os.O_RDWR if write else os.O_RDONLY)
    except FileNotFoundError:
        raise CameraError(f"{path} not found: is the imx708-csi service running? (systemctl status imx708-csi)")
    try:
        return mmap.mmap(fd, 0, access=mmap.ACCESS_WRITE if write else mmap.ACCESS_READ)
    finally:
        os.close(fd)


def _cv2():
    try:
        import cv2
    except ImportError:
        raise CameraError("this needs OpenCV: pip install 'rdk-imx708[opencv]' (or apt install python3-opencv)")
    return cv2


class Camera:
    """A client of the capture service. ``prefix`` is the shared memory name the service uses."""

    def __init__(self, prefix: str = "imx708_csi", shm_dir: str = "/dev/shm"):
        base = os.path.join(shm_dir, prefix)
        self._ctl = _map(base + "_ctl", write=True)
        self._maps = {"still": _map(base + "_still"), "preview": _map(base + "_preview")}

    # context manager
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self) -> None:
        for m in [self._ctl, *self._maps.values()]:
            m.close()

    # status
    def status(self) -> dict:
        d = dict(zip(FIELDS, CONTROL.unpack_from(self._ctl, 0)))
        if d["magic"] != MAGIC:
            raise CameraError("the capture service has not started yet")
        return d

    @property
    def streaming(self) -> bool:
        return self.status()["state"] == STREAMING

    @property
    def lens(self) -> int:
        """The lens position now: 0 is far, 1023 near (about 555 is 40 cm)."""
        return self.status()["focus_pos"]

    # frames
    def frame(self, which: str = "still", after_ns: int = 0, timeout: float = 2.0):
        """``(info, nv12)`` for the newest frame (stamped after ``after_ns`` if given). ``info`` has width,
        height, frame_id, timestamp_ns. A frame is kept only if the service did not write it meanwhile."""
        buf, end = self._maps[which], time.monotonic() + timeout
        while time.monotonic() < end:
            magic, _, seq, width, height, stride, _, size, frame_id, stamp, arrival, _ = FRAME.unpack_from(buf, 0)
            if magic == MAGIC and seq % 2 == 0 and size and stamp >= after_ns and DATA_OFFSET + size <= len(buf):
                pixels = np.frombuffer(buf, np.uint8, size, DATA_OFFSET).reshape(height * 3 // 2, stride).copy()
                if struct.unpack_from("<I", buf, 8)[0] == seq:
                    return ({"width": width, "height": height, "frame_id": frame_id, "timestamp_ns": stamp,
                             "arrival_ns": arrival}, pixels[:, :width])
            time.sleep(0.002)
        raise CameraError("no frame: is the camera streaming? (systemctl status imx708-csi)")

    def bgr(self, which: str = "still", after_ns: int = 0) -> np.ndarray:
        cv2 = _cv2()
        return cv2.cvtColor(np.ascontiguousarray(self.frame(which, after_ns)[1]), cv2.COLOR_YUV2BGR_NV12)

    def gray(self, which: str = "still") -> np.ndarray:
        """Brightness only, no colour conversion: the cheapest picture for text or shape detection."""
        info, nv12 = self.frame(which)
        return np.ascontiguousarray(nv12[: info["height"]])

    def photo(self) -> np.ndarray:
        """The newest full-resolution picture, BGR."""
        return self.bgr("still")

    def save(self, path: str, which: str = "still", quality: int = 92) -> str:
        cv2 = _cv2()
        if not cv2.imwrite(path, self.bgr(which), [cv2.IMWRITE_JPEG_QUALITY, quality]):
            raise CameraError(f"could not write {path}")
        return path

    def stream(self, which: str = "preview", fps: float | None = None):
        """Yield BGR frames as they arrive (each new frame once). ``fps`` caps the rate."""
        last, gap = -1, (1.0 / fps if fps else 0.0)
        while True:
            t = time.monotonic()
            info, _ = self.frame(which)
            if info["frame_id"] != last:
                last = info["frame_id"]
                yield self.bgr(which)
            rest = gap - (time.monotonic() - t)
            time.sleep(rest if rest > 0 else 0.005)

    # lens
    def move_lens(self, pos: int, timeout: float = 1.0) -> int:
        """Move the lens; returns when the service says it stopped (CLOCK_MONOTONIC ns)."""
        s = self.status()
        pos = int(max(s["focus_min"], min(s["focus_max"], pos)))
        seq = (s["focus_req_seq"] + 1) & 0xFFFFFFFF
        struct.pack_into("<I", self._ctl, FOCUS_REQ, pos)
        struct.pack_into("<I", self._ctl, FOCUS_REQ_SEQ, seq)
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            s = self.status()
            if s["focus_ack"] == seq:
                return s["focus_settled_ns"]
            time.sleep(0.001)
        raise CameraError("the service did not move the lens")

    def _clean_after(self, settled_ns: int) -> int:
        # A frame is stamped about one frame time after its exposure began, so frames stamped just after the
        # lens stopped still show the old position (measured: clean from 135 ms at 14 fps).
        fps = self.status()["fps"] or 14
        return settled_ns + int(1.35e9 / fps) + 40_000_000

    def sharpness(self, pos: int | None = None, region=(0.3, 0.7, 0.3, 0.7)) -> float:
        """Edge strength in ``region`` (top, bottom, left, right as fractions), after moving the lens to
        ``pos`` if given. Higher is sharper."""
        cv2 = _cv2()
        after = self._clean_after(self.move_lens(pos)) if pos is not None else 0
        info, nv12 = self.frame("still", after)
        h, w = info["height"], info["width"]
        y0, y1, x0, x1 = int(h * region[0]), int(h * region[1]), int(w * region[2]), int(w * region[3])
        small = cv2.resize(nv12[y0:y1, x0:x1], None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
        gx, gy = cv2.Sobel(small, cv2.CV_32F, 1, 0), cv2.Sobel(small, cv2.CV_32F, 0, 1)
        return float(np.mean(gx * gx + gy * gy))

    def autofocus(self, lo: int = 400, hi: int = 840, step: int = 40, region=(0.3, 0.7, 0.3, 0.7)) -> int:
        """Full sweep, coarse then fine: finds the best position anywhere in the range (about 4 s)."""
        coarse = {p: self.sharpness(p, region) for p in range(lo, hi + 1, step)}
        best = max(coarse, key=coarse.get)
        fine = {p: self.sharpness(p, region) for p in range(max(lo, best - step), min(hi, best + step) + 1, step // 4)}
        best = max(fine, key=fine.get)
        self.move_lens(best)
        return best

    def focus(self, step: int = 40, region=(0.3, 0.7, 0.3, 0.7), lo: int = 300, hi: int = 1000) -> int:
        """Quick autofocus: climb from where the lens is now, halving the step at each turn. Usually about
        3 s (measured) when the subject moved only a little; use autofocus() for a full search."""
        pos = self.lens
        best = self.sharpness(pos, region)
        while step >= 5:
            moved = False
            for d in (step, -step):
                p = max(lo, min(hi, pos + d))
                if p == pos:
                    continue
                v = self.sharpness(p, region)
                if v > best:
                    pos, best, moved = p, v, True
                    break
            if not moved:
                step //= 2
        self.move_lens(pos)
        return pos
