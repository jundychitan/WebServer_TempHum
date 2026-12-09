"""Publish fake ESP32 RTU messages for N sensors (default 72) to test the server.

Mimics the firmware: retained "online" on <base>/status with "offline" as Last
Will, a reading every --interval seconds on <base>/data, and "record": true on
the first reading at or after each --record-min clock boundary.

    python tools/simulate_sensors.py --host localhost --sensors 72 --interval 10
"""
from __future__ import annotations

import argparse
import asyncio
import json
import math
import random
from datetime import datetime, timedelta, timezone

import aiomqtt

PHT = timezone(timedelta(hours=8))
LOCATIONS = ["Server Room 1", "Server Room 2", "Warehouse A", "Warehouse B",
             "Cold Room", "Production Floor", "Laboratory", "Office"]


def status(v: float, low: float, high: float) -> str:
    return "LOW" if v < low else "HIGH" if v > high else "OK"


async def sensor(i: int, args) -> None:
    mac_bytes = [0xA4, 0xCF, 0x12, 0x00, i // 256, i % 256]
    mac = ":".join(f"{b:02X}" for b in mac_bytes)
    dev = mac.replace(":", "")
    base = f"esp32rtu/{dev}"
    location = LOCATIONS[i % len(LOCATIONS)]
    # Sensor name as set on the device's Program Settings page; every 10th is
    # left blank, like a device that was never named (the portal shows its ID)
    name = "" if i % 10 == 9 else f"{location} {i // len(LOCATIONS) + 1}"
    phase = random.random() * 2 * math.pi
    last_record_slot = None
    will = aiomqtt.Will(f"{base}/status", "offline", retain=True)
    async with aiomqtt.Client(args.host, args.port, username=args.username, password=args.password,
                              identifier=f"sim-{dev}", will=will) as client:
        await client.publish(f"{base}/status", "online", retain=True)
        await asyncio.sleep(random.random() * args.interval)   # spread the load
        while True:
            now = datetime.now(PHT)
            t = now.timestamp()
            temp = round(25 + 8 * math.sin(t / 600 + phase) + random.uniform(-0.2, 0.2), 2)
            hum = round(55 + 20 * math.sin(t / 900 + phase) + random.uniform(-0.5, 0.5), 2)
            slot = int(t // (args.record_min * 60))
            record = slot != last_record_slot
            last_record_slot = slot
            msg = {
                "mac": mac, "device": dev, "ip": f"192.168.1.{100 + i % 150}",
                "name": name, "location": location,
                "time": now.replace(microsecond=0).isoformat(), "simulated": True,
                "temperature": temp, "humidity": hum,
                "temperature_status": status(temp, 18, 30), "humidity_status": status(hum, 40, 70),
                "limits": {"temperature": {"low": 18, "high": 30}, "humidity": {"low": 40, "high": 70}},
                "interval_s": args.interval, "record_interval_min": args.record_min, "record": record,
                "rssi": random.randint(-80, -45), "uptime_s": int(t) % 100000,
            }
            await client.publish(f"{base}/data", json.dumps(msg))
            await asyncio.sleep(args.interval)


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="localhost")
    ap.add_argument("--port", type=int, default=1883)
    ap.add_argument("--username")
    ap.add_argument("--password")
    ap.add_argument("--sensors", type=int, default=72)
    ap.add_argument("--interval", type=int, default=10, help="seconds between readings")
    ap.add_argument("--record-min", type=int, default=5, help="record interval in minutes")
    args = ap.parse_args()
    await asyncio.gather(*(sensor(i, args) for i in range(args.sensors)))


if __name__ == "__main__":
    asyncio.run(main())
