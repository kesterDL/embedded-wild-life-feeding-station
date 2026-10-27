"""Camera Service for Raspberry Pi Zero W.

Controls CSI Camera Module via rpicam-vid / libcamera-vid to capture
hardware-encoded 1080p H.264 video packaged into MP4.
"""

import os
import shutil
import subprocess
import time
from typing import List, Optional


class CameraError(Exception):
    """Raised when camera initialization or recording fails."""
    pass


class CameraService:
    def __init__(
        self,
        width: int = 1920,
        height: int = 1080,
        fps: int = 25,
        duration_ms: int = 20000,
        binary: Optional[str] = None
    ):
        self.width = width
        self.height = height
        self.fps = fps
        self.duration_ms = duration_ms
        self.binary = binary
        self.last_record_duration: float = 0.0
        self.last_mux_duration: float = 0.0

    def resolve_binary(self) -> str:
        """Determines whether rpicam-vid or legacy libcamera-vid is present."""
        if self.binary:
            return self.binary

        for candidate in ["rpicam-vid", "libcamera-vid"]:
            path = shutil.which(candidate)
            if path:
                return path

        return "rpicam-vid"

    def wait_for_camera(self, timeout_sec: float = 8.0, poll_interval: float = 0.5) -> bool:
        """Polls until the CSI camera sensor is detected by libcamera / rpicam-apps.

        During cold fast-boots, systemd may reach basic.target before the kernel
        driver (unicam) and I2C sensor driver have finished binding.
        """
        binary = self.resolve_binary()
        candidates = []
        if "rpicam" in binary:
            candidates.extend(["rpicam-hello", "rpicam-vid"])
        else:
            candidates.extend(["libcamera-hello", "libcamera-vid"])

        tool = None
        for cand in candidates:
            p = shutil.which(cand)
            if p:
                tool = p
                break

        if not tool:
            return True

        deadline = time.time() + timeout_sec
        while time.time() < deadline:
            try:
                res = subprocess.run(
                    [tool, "--list-cameras"],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    timeout=4,
                    check=False
                )
                stdout = res.stdout if isinstance(res.stdout, str) else str(res.stdout or "")
                stderr = res.stderr if isinstance(res.stderr, str) else str(res.stderr or "")
                output = f"{stdout}\n{stderr}".strip()
                if "Available cameras" in output or "seq" in output:
                    return True
            except Exception:
                pass
            time.sleep(poll_interval)

        return False

    def build_command(self, output_path: str) -> List[str]:
        """Constructs the command line arguments for the camera capture tool."""
        binary = self.resolve_binary()
        cmd = [
            binary,
            "--width", str(self.width),
            "--height", str(self.height),
            "--framerate", str(self.fps),
            "-t", str(self.duration_ms),
            "--nopreview",
            "-o", output_path
        ]
        return cmd

    def record_video(
        self,
        output_path: str,
        retries: int = 1,
        retry_delay_s: float = 1.0
    ) -> bool:
        """Executes the video recording subprocess.

        If MP4 output is requested and MP4Box or ffmpeg is installed, captures
        an elementary H.264 stream and muxes it with constant timestamps.

        Raises:
            CameraError: If the recording process fails or returns non-zero.
        """
        wants_mp4 = output_path.lower().endswith(".mp4")
        mp4box = shutil.which("MP4Box")
        ffmpeg = shutil.which("ffmpeg")
        has_muxer = bool(mp4box or ffmpeg)

        if wants_mp4 and has_muxer:
            raw_target = os.path.splitext(output_path)[0] + "_temp.h264"
        elif wants_mp4 and not has_muxer:
            # When no containerizer is available, save with genuine .h264 extension
            # to prevent writing raw elementary streams into a corrupt .mp4 file.
            raw_target = os.path.splitext(output_path)[0] + ".h264"
        else:
            raw_target = output_path

        cmd = self.build_command(raw_target)
        last_error = None
        for attempt in range(1, retries + 2):
            try:
                t0 = time.time()
                result = subprocess.run(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    check=False
                )
                self.last_record_duration = round(time.time() - t0, 2)
                if result.returncode == 0:
                    last_error = None
                    break

                last_error = f"Camera recording failed (code {result.returncode}): {result.stderr.strip()}"
                if attempt <= retries:
                    time.sleep(retry_delay_s)
            except FileNotFoundError as e:
                raise CameraError(f"Camera capture binary not found: {e}")

        if last_error:
            raise CameraError(last_error)

        # Mux raw stream into MP4 container if applicable
        if wants_mp4 and (mp4box or ffmpeg):
            if mp4box:
                mux_cmd = [mp4box, "-fps", str(self.fps), "-add", raw_target, output_path]
            else:
                mux_cmd = [ffmpeg, "-framerate", str(self.fps), "-i", raw_target, "-c", "copy", "-y", output_path]

            t1 = time.time()
            mux_res = subprocess.run(
                mux_cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                check=False
            )
            self.last_mux_duration = round(time.time() - t1, 2)
            try:
                if os.path.exists(raw_target):
                    os.remove(raw_target)
            except OSError:
                pass

            if mux_res.returncode != 0:
                raise CameraError(f"MP4 muxing failed (code {mux_res.returncode})")

        return True
