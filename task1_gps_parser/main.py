#!/usr/bin/env python3
"""UART + парсинг GPS (NMEA $GPGGA).

Завдання:
  - читає GPS-дані з UART (/dev/ttyUSB0, 9600 baud);
  - парсить $GPGGA;
  - друкує широту, довготу, кількість супутників.

Запуск на Windows без заліза:
  python gps.py --file sample.txt
"""

import argparse
import logging
import sys
from dataclasses import dataclass
from typing import Iterable, Optional

LOG = logging.getLogger("gps")

DEFAULT_PORT = "/dev/ttyUSB0"
DEFAULT_BAUD = 9600
DEFAULT_TIMEOUT = 2.0


# ---------- модель даних ----------

@dataclass(frozen=True)
class GpsFix:
    lat: float        # десяткові градуси (від'ємна = південь)
    lon: float
    lat_hem: str      # 'N' / 'S'
    lon_hem: str      # 'E' / 'W'
    satellites: int


# ---------- парсинг ----------

def check_checksum(line: str) -> bool:
    """Перевіряє XOR-контрольну суму NMEA (між '$' і '*')."""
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
    """ddmm.mmmm / dddmm.mmmm -> десяткові градуси."""
    if "." not in value:
        raise ValueError(f"немає десяткової точки: {value!r}")
    int_part, frac_part = value.split(".", 1)
    if len(int_part) < 3:
        raise ValueError(f"занадто коротка координата: {value!r}")
    degrees = int(int_part[:-2])
    minutes = float(f"{int_part[-2:]}.{frac_part}")
    if not 0.0 <= minutes < 60.0:
        raise ValueError(f"хвилини поза діапазоном: {minutes}")
    if hemisphere in ("S", "W"):
        return -(degrees + minutes / 60.0)
    if hemisphere in ("N", "E"):
        return degrees + minutes / 60.0
    raise ValueError(f"невірна півкуля: {hemisphere!r}")


def parse_gga(line: str, verify_checksum: bool = True) -> Optional[GpsFix]:
    """Парсить один рядок. Повертає GpsFix або None (з логом причини)."""
    line = line.strip()
    if not line:
        return None
    if not line.startswith("$GPGGA"):
        return None                      # інші речення пропускаємо мовчки
    if verify_checksum and not check_checksum(line):
        LOG.warning("Погана контрольна сума: %s", line)
        return None
    body = line.split("*", 1)[0]
    fields = body.split(",")
    if len(fields) < 8:
        LOG.warning("Занадто коротка GGA (%d полів): %s", len(fields), line)
        return None
    fix_quality = fields[6]
    if fix_quality in ("", "0"):
        LOG.info("Немає фіксу (quality=%r)", fix_quality)
        return None
    try:
        lat = nmea_to_decimal(fields[2], fields[3])
        lon = nmea_to_decimal(fields[4], fields[5])
        sat = int(fields[7]) if fields[7] else 0
    except (ValueError, IndexError) as e:
        LOG.warning("Помилка парсингу (%s): %s", e, line)
        return None
    return GpsFix(lat=lat, lon=lon,
                  lat_hem=fields[3], lon_hem=fields[5],
                  satellites=sat)


def format_fix(fix: GpsFix) -> str:
    return (f"GPS: {abs(fix.lat):.4f}° {fix.lat_hem}, "
            f"{abs(fix.lon):.4f}° {fix.lon_hem} | Супутники: {fix.satellites}")


# ---------- джерела рядків ----------

def iter_file(path: str) -> Iterable[str]:
    """Порядкове читання NMEA з файлу (для тестів без заліза)."""
    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            yield line.rstrip("\r\n")


def iter_uart(port: str, baud: int,
              timeout: float = DEFAULT_TIMEOUT) -> Iterable[str]:
    """Читає рядки з UART. Помилки обгортаються в RuntimeError."""
    try:
        import serial  # pyserial
    except ImportError as e:
        raise RuntimeError(
            "pyserial не встановлено. Виконайте: pip install pyserial"
        ) from e

    try:
        with serial.Serial(port, baud, timeout=timeout) as ser:
            LOG.info("Відкрито порт %s @ %d baud", port, baud)
            while True:
                try:
                    raw = ser.readline()
                except serial.SerialException as e:
                    raise RuntimeError(f"Помилка читання порту: {e}") from e
                if not raw:
                    LOG.debug("Таймаут читання, чекаємо дані...")
                    continue
                line = raw.decode("ascii", errors="ignore").strip()
                if line:
                    yield line
    except serial.SerialException as e:
        raise RuntimeError(f"Помилка порту {port}: {e}") from e


# ---------- сценарій ----------

def run(lines: Iterable[str], verify_checksum: bool = True) -> int:
    count = 0
    for line in lines:
        fix = parse_gga(line, verify_checksum=verify_checksum)
        if fix is not None:
            print(format_fix(fix))
            count += 1
    if count:
        LOG.info("Оброблено валідних рядків: %d", count)
    else:
        LOG.info("Валідних $GPGGA не знайдено")
    return count


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="UART + NMEA $GPGGA parser")
    parser.add_argument("--file", metavar="PATH",
                        help="читати NMEA з файлу замість UART")
    parser.add_argument("--port", default=DEFAULT_PORT,
                        help=f"послідовний порт (за замовчуванням {DEFAULT_PORT}; "
                             f"на Windows зазвичай COM3)")
    parser.add_argument("--baud", type=int, default=DEFAULT_BAUD,
                        help=f"швидкість (за замовчуванням {DEFAULT_BAUD})")
    parser.add_argument("--no-checksum", action="store_true",
                        help="не перевіряти контрольну суму NMEA")
    parser.add_argument("-v", "--verbose", action="store_true",
                        help="докладне логування (DEBUG)")
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)s: %(message)s",
    )

    verify = not args.no_checksum

    try:
        if args.file:
            run(iter_file(args.file), verify_checksum=verify)
        else:
            run(iter_uart(args.port, args.baud), verify_checksum=verify)
    except FileNotFoundError:
        LOG.error("Файл не знайдено: %s", args.file)
        return 2
    except RuntimeError as e:
        LOG.error("%s", e)
        return 1
    except KeyboardInterrupt:
        LOG.info("Перервано користувачем")
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main())