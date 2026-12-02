#!/usr/bin/env python3
"""ROS2-нода: читает NMEA $GPGGA из UART и публикует /gps_position (GpsPosition)."""

import threading
import time
from typing import Optional, Tuple

import rclpy
from rclpy.node import Node

from gps_interfaces.msg import GpsPosition


# ---------- парсинг NMEA (как в Task 1) ----------

def check_checksum(line: str) -> bool:
    line = line.strip()
    if not line.startswith("$"):
        return False
    body, sep, cs = line[1:].partition("*")
    if not sep or len(cs) < 2:
        return False
    try:
        expected = int(cs[:2], 16)
    except ValueError:
        return False
    computed = 0
    for ch in body:
        computed ^= ord(ch)
    return computed == expected


def nmea_to_decimal(value: str, hemisphere: str) -> float:
    if "." not in value:
        raise ValueError(f"нет десятичной точки: {value!r}")
    int_part, frac_part = value.split(".", 1)
    if len(int_part) < 3:
        raise ValueError(f"слишком короткая координата: {value!r}")
    degrees = int(int_part[:-2])
    minutes = float(f"{int_part[-2:]}.{frac_part}")
    if not 0.0 <= minutes < 60.0:
        raise ValueError(f"минуты вне диапазона: {minutes}")
    if hemisphere in ("S", "W"):
        return -(degrees + minutes / 60.0)
    if hemisphere in ("N", "E"):
        return degrees + minutes / 60.0
    raise ValueError(f"неверное полушарие: {hemisphere!r}")


def parse_gga(line: str, verify_checksum: bool = True) -> Optional[Tuple[float, float, int]]:
    """Возвращает (lat, lon, satellites) или None."""
    line = line.strip()
    if not line or not line.startswith("$GPGGA"):
        return None
    if verify_checksum and not check_checksum(line):
        return None
    body = line.split("*", 1)[0]
    fields = body.split(",")
    if len(fields) < 8:
        return None
    if fields[6] in ("", "0"):          # нет фикса
        return None
    try:
        lat = nmea_to_decimal(fields[2], fields[3])
        lon = nmea_to_decimal(fields[4], fields[5])
        sat = int(fields[7]) if fields[7] else 0
    except (ValueError, IndexError):
        return None
    return lat, lon, sat


# ---------- ROS2-нода ----------

class GpsNode(Node):
    def __init__(self) -> None:
        super().__init__("gps_node")

        # параметры (все настраиваются через --ros-args -p name:=value)
        self.declare_parameter("port", "/dev/ttyUSB0")
        self.declare_parameter("baud", 9600)
        self.declare_parameter("timeout", 2.0)
        self.declare_parameter("file", "")            # если задан — читаем из файла
        self.declare_parameter("verify_checksum", True)
        self.declare_parameter("publish_rate", 1.0)   # Гц

        self._port = self.get_parameter("port").value
        self._baud = int(self.get_parameter("baud").value)
        self._timeout = float(self.get_parameter("timeout").value)
        self._file = self.get_parameter("file").value or ""
        self._verify = bool(self.get_parameter("verify_checksum").value)
        self._rate = float(self.get_parameter("publish_rate").value)

        self._lock = threading.Lock()
        self._last: Optional[Tuple[float, float, int]] = None
        self._stop = threading.Event()

        self._pub = self.create_publisher(GpsPosition, "gps_position", 10)

        self._reader = threading.Thread(target=self._reader_loop, daemon=True)
        self._reader.start()
        self.create_timer(1.0 / self._rate, self._publish_cb)

        src = f"file:{self._file}" if self._file else f"port:{self._port}@{self._baud}"
        self.get_logger().info(
            f"gps_node запущена (source={src}, pub_rate={self._rate} Hz)"
        )

    # ----- фоновое чтение -----

    def _reader_loop(self) -> None:
        if self._file:
            self._read_file_loop(self._file)
        else:
            self._read_uart_loop()

    def _read_file_loop(self, path: str) -> None:
        try:
            while not self._stop.is_set():
                with open(path, "r", encoding="utf-8", errors="ignore") as f:
                    for line in f:
                        if self._stop.is_set():
                            return
                        self._handle_line(line.rstrip("\r\n"))
                        time.sleep(1.0)          # имитация потока 1 Гц
        except FileNotFoundError:
            self.get_logger().error(f"Файл не найден: {path}")
        except Exception as e:
            self.get_logger().error(f"Ошибка чтения файла: {e}")

    def _read_uart_loop(self) -> None:
        try:
            import serial
        except ImportError:
            self.get_logger().error(
                "pyserial не установлен: pip install pyserial"
            )
            return
        while not self._stop.is_set():
            try:
                with serial.Serial(self._port, self._baud,
                                   timeout=self._timeout) as ser:
                    self.get_logger().info(
                        f"Открыт порт {self._port} @ {self._baud} baud"
                    )
                    while not self._stop.is_set():
                        raw = ser.readline()
                        if not raw:
                            continue
                        self._handle_line(
                            raw.decode("ascii", errors="ignore").strip()
                        )
            except serial.SerialException as e:
                msg = f"Ошибка порта {self._port}: {e}"
                if "Permission denied" in str(e):
                    msg += ("\n  Linux: добавьте пользователя в группу dialout "
                            "(sudo usermod -aG dialout $USER, затем перелогиньтесь)")
                self.get_logger().error(msg + " — повтор через 2 с")
                time.sleep(2.0)
            except Exception as e:
                self.get_logger().error(f"Ошибка чтения UART: {e}")
                time.sleep(2.0)

    def _handle_line(self, line: str) -> None:
        fix = parse_gga(line, verify_checksum=self._verify)
        if fix is not None:
            with self._lock:
                self._last = fix

    # ----- публикация -----

    def _publish_cb(self) -> None:
        with self._lock:
            fix = self._last
        if fix is None:
            return
        lat, lon, sat = fix
        msg = GpsPosition()
        msg.latitude = float(lat)
        msg.longitude = float(lon)
        msg.satellites = int(sat)
        self._pub.publish(msg)
        self.get_logger().debug(
            f"publish: lat={lat:.6f} lon={lon:.6f} sat={sat}"
        )

    def destroy_node(self) -> bool:
        self._stop.set()
        if self._reader.is_alive():
            self._reader.join(timeout=2.0)
        return super().destroy_node()


def main(argv=None) -> None:
    rclpy.init(args=argv)
    node = GpsNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == "__main__":
    main()