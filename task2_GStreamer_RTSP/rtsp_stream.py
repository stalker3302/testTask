#!/usr/bin/env python3
"""
RTSP відеосервер — Варіант A (GStreamer + RTSP).
Один самодостатній скрипт: перевіряє залежності, запускає RTSP-сервер.

Джерело: videotestsrc (640x480@30fps) — камера не потрібна.
Потік: rtsp://localhost:8554/test
"""
import sys
import subprocess


def ensure_deps():
    """Перевіряє елементи GStreamer і Python-біндинги. Повертає модулі."""
    # 1. Перевірка плагінів GStreamer
    required_elements = ['videotestsrc', 'x264enc', 'rtph264pay']
    missing = []
    for el in required_elements:
        r = subprocess.run(
            ['gst-inspect-1.0', el],
            capture_output=True, text=True
        )
        if r.returncode != 0 or 'No such element' in r.stderr:
            missing.append(el)
    if missing:
        print(f"❌ Не знайдено елементи GStreamer: {', '.join(missing)}")
        print("Встановіть: sudo apt install gstreamer1.0-plugins-ugly gstreamer1.0-plugins-good")
        sys.exit(1)

    # 2. Перевірка Python-біндингів
    try:
        import gi
        gi.require_version('Gst', '1.0')
        gi.require_version('GstRtspServer', '1.0')
        from gi.repository import Gst, GstRtspServer, GLib
    except (ImportError, ValueError) as e:
        print(f"❌ Не знайдено Python-біндинги GStreamer: {e}")
        print("Встановіть: sudo apt install python3-gi gir1.2-gst-rtsp-server-1.0")
        sys.exit(1)

    return Gst, GstRtspServer, GLib


def main():
    Gst, GstRtspServer, GLib = ensure_deps()
    Gst.init(None)

    server = GstRtspServer.RTSPServer()
    server.set_service("8554")

    factory = GstRtspServer.RTSPMediaFactory()
    factory.set_launch(
        "( videotestsrc is-live=true ! "
        "video/x-raw,width=640,height=480,framerate=30/1 ! "
        "videoconvert ! "
        "x264enc tune=zerolatency speed-preset=ultrafast ! "
        "video/x-h264,profile=main ! "
        "rtph264pay name=pay0 pt=96 config-interval=1 )"
    )
    factory.set_shared(True)

    server.get_mount_points().add_factory("/test", factory)
    server.attach(None)

    print("✅ RTSP сервер запущено: rtsp://localhost:8554/test")
    print("   Перевірка: ffplay rtsp://localhost:8554/test")
    print("   Зупинка: Ctrl+C")

    GLib.MainLoop().run()


if __name__ == '__main__':
    main()