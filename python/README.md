# rdk-imx708: the Camera Module 3 on the RDK X5, from Python

Photos, live frames and autofocus for the Raspberry Pi Camera Module 3 (Sony IMX708) on the D-Robotics RDK X5. Needs the `imx708-csi` capture service from this repository running.

## Install

On the board:

```bash
pip install "rdk-imx708[opencv] @ git+https://github.com/QuantabytePK/rdk-x5-imx708#subdirectory=python"
```

(If the system OpenCV is already installed, `apt install python3-opencv`, leave out `[opencv]`.)

## Use

```python
from rdk_imx708 import Camera

with Camera() as cam:
    img = cam.photo()              # full resolution, BGR numpy array (2592 x 4096 x 3)
    cam.save("photo.jpg")          # JPEG of the newest full frame
    cam.focus()                    # quick autofocus on the middle of the view
    cam.autofocus()                # full sweep, finds focus anywhere (about 4 s)
    cam.move_lens(600)             # 0 is far, 1023 near; about 555 is 40 cm
    small = cam.gray("preview")    # brightness only, the cheapest picture
    for frame in cam.stream(fps=10):   # live preview frames, BGR
        ...
```

Every picture is a memory copy from the capture service: no mode switch, no waiting.

## Command line

```bash
rdk-imx708 info                 # resolution, frame rate, lens position
rdk-imx708 photo shot.jpg       # save a full-resolution photo
rdk-imx708 lens 600             # move the lens
rdk-imx708 focus [--full]       # quick or full autofocus
```

## Measured on the RDK X5

| | |
|---|---|
| Full photo (4096 x 2592) | a memory copy plus colour conversion |
| Preview stream | about 15 frames a second |
| Quick focus | about 3 s |
| Full autofocus sweep | about 4 s |

Copyright (C) 2026 QuantaByte Private Limited. GPL-2.0-only. By Malik Zohaib Mustafa.
