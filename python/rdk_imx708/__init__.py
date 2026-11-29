# SPDX-License-Identifier: GPL-2.0-only
# Copyright (C) 2026 QuantaByte Private Limited
"""rdk_imx708: the Raspberry Pi Camera Module 3 on the D-Robotics RDK X5, from Python.

    from rdk_imx708 import Camera
    with Camera() as cam:
        img = cam.photo()            # BGR numpy array, full resolution
        cam.save("photo.jpg")
        cam.focus()                  # quick autofocus on the middle of the view
        for frame in cam.stream():   # preview frames as they arrive
            ...

Needs the imx708-csi service from https://github.com/QuantabytePK/rdk-x5-imx708 running.
Copyright (C) 2026 QuantaByte Private Limited. GPL-2.0-only.
"""
from .camera import Camera, CameraError

__all__ = ["Camera", "CameraError"]
__version__ = "0.1.0"
