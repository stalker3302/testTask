# Завдання 3 — ROS2-нода `gps_publisher`

Нода зчитує NMEA `$GPGGA` з UART і публікує в `/gps_position`
(`gps_interfaces/msg/GpsPosition`: latitude, longitude, satellites).

## Що потрібно

- ROS2 (перевірено на ROS2 Lyrical, Ubuntu 26.04)
- Пакети: `build-essential`, `python3-colcon-common-extensions`, `python3-serial`

```bash
sudo apt install -y build-essential python3-colcon-common-extensions python3-serial
```

## Збирання

```bash
source /opt/ros/lyrical/setup.bash
colcon build --symlink-install
source install/setup.bash
```

## Запуск з реальним GPS

```bash
ros2 run gps_publisher gps_node --ros-args -p port:=/dev/ttyUSB0
```

Порт і швидкість задаються параметрами (`-p port:=...`, `-p baud:=...`).

## Перевірка без заліза

Термінал 1:
```bash
source /opt/ros/lyrical/setup.bash
source install/setup.bash
ros2 run gps_publisher gps_node --ros-args -p file:=sample.txt
```

Термінал 2:
```bash
source /opt/ros/lyrical/setup.bash
source install/setup.bash
ros2 topic echo /gps_position
```



## Доступ до порту (Linux, одноразово)

```bash
sudo usermod -aG dialout $USER
```
Потім перелогінитися.
