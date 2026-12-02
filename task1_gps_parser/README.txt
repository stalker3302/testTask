gps.py — UART + парсинг NMEA $GPGGA
Читає NMEA з UART (/dev/ttyUSB0, 9600 baud) або з файлу, парсить $GPGGA,
друкує широту, довготу та кількість супутників.

Запуск без заліза (лише stdlib):
python3 gps.py --file sample.txt

Запуск з реальним GPS-модулем:
python3 gps.py # порт/baud за замовчуванням: /dev/ttyUSB0 9600

На Linux для доступу до порту потрібна група dialout:
sudo usermod -aG dialout $USER # потім перелогінитися