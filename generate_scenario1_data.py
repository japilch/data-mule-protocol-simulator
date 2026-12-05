"""Generates input data for scenario 1.

device_count devices with identical range, memory and speed move fully randomly over the area (every
waypoint is drawn uniformly from the whole area). Every device sends one individual message to every
other device, all available from t=0; there are no group messages. Parameters are set in Config.
"""
import json
import os
import random
from dataclasses import dataclass


@dataclass
class Config:
    seed: int = 42  # None gives different data on every run

    device_count: int = 50

    # area in metres
    area_width_m: float = 2000
    area_height_m: float = 2000
    min_waypoints_per_route: int = 4
    max_waypoints_per_route: int = 10

    # identical for all devices
    speed_mps: float = 10
    radio_range_m: float = 50
    available_memory_kb: int = 1500

    # the only parameter drawn per device
    transfer_speed_min_kbps: float = 120
    transfer_speed_max_kbps: float = 150

    # not specified by the scenario - same ranges as in generate_test_data.py
    scan_interval_min_ms: int = 100
    scan_interval_max_ms: int = 1000
    scan_duration_fraction_min: float = 0.1  # scan_duration as a fraction of scan_interval
    scan_duration_fraction_max: float = 0.5
    advertising_interval_min_ms: int = 100
    advertising_interval_max_ms: int = 1000

    battery_capacity_min_uah: int = 500000
    battery_capacity_max_uah: int = 3000000
    radio_off_consumption_min: float = 0.05
    radio_off_consumption_max: float = 0.3
    sending_consumption_min: float = 6.0
    sending_consumption_max: float = 15.0
    receiving_consumption_min: float = 3.0
    receiving_consumption_max: float = 8.0

    min_message_length_bytes: int = 500
    max_message_length_bytes: int = 1000

    devices_output_path: str = "data/devices/scenario1_devices.json"
    messages_output_path: str = "data/messages/scenario1_messages.json"
    routes_output_dir: str = "data/routes/scenario1"


def kbps_to_bytes_per_ms(kbps):
    return kbps / 8.0


def generate_route_points(rng, config):
    """Random number of waypoints, each drawn uniformly from the whole area."""
    waypoint_count = rng.randint(config.min_waypoints_per_route, config.max_waypoints_per_route)
    return [
        [round(rng.uniform(0, config.area_width_m), 1), round(rng.uniform(0, config.area_height_m), 1)]
        for _ in range(waypoint_count)
    ]


def generate_devices(rng, config):
    device_addresses = list(range(1, config.device_count + 1))
    os.makedirs(config.routes_output_dir, exist_ok=True)

    devices = []
    for address in device_addresses:
        route_points = generate_route_points(rng, config)
        route_file_path = f"{config.routes_output_dir}/route_device_{address}.json"
        with open(route_file_path, 'w', encoding='utf-8') as f:
            json.dump({"route": route_points}, f, indent=2)

        scan_interval = rng.randint(config.scan_interval_min_ms, config.scan_interval_max_ms)
        scan_duration_fraction = rng.uniform(config.scan_duration_fraction_min, config.scan_duration_fraction_max)

        devices.append({
            "address": address,
            "groupAddress": address,  # unused - there are no group messages in this scenario
            "routeFilePath": route_file_path,
            "speed": config.speed_mps,
            "availableMemory": config.available_memory_kb,
            "batteryCapacity": rng.randint(config.battery_capacity_min_uah, config.battery_capacity_max_uah),
            "radioOffPowerConsumption": round(rng.uniform(config.radio_off_consumption_min, config.radio_off_consumption_max), 3),
            "sendingPowerConsumption": round(rng.uniform(config.sending_consumption_min, config.sending_consumption_max), 2),
            "receivingPowerConsumption": round(rng.uniform(config.receiving_consumption_min, config.receiving_consumption_max), 2),
            "radioRange": config.radio_range_m,
            "scanInterval": scan_interval,
            "scanDuration": max(1, round(scan_interval * scan_duration_fraction)),
            "advertisingInterval": rng.randint(config.advertising_interval_min_ms, config.advertising_interval_max_ms),
            "transferSpeed": round(kbps_to_bytes_per_ms(rng.uniform(config.transfer_speed_min_kbps, config.transfer_speed_max_kbps)), 3),
        })

    return devices, device_addresses


def generate_messages(rng, config, device_addresses):
    """One individual message from every device to every other device, all available from t=0."""
    messages = []
    for sender_address in device_addresses:
        for recipient_address in device_addresses:
            if recipient_address == sender_address:
                continue
            messages.append({
                "senderAddress": sender_address,
                "recipientAddress": recipient_address,
                "isRecipientGroup": False,
                "availableFrom": 0,
                "length": rng.randint(config.min_message_length_bytes, config.max_message_length_bytes),
            })

    return messages


def main():
    config = Config()
    rng = random.Random(config.seed)

    devices, device_addresses = generate_devices(rng, config)
    messages = generate_messages(rng, config, device_addresses)

    os.makedirs(os.path.dirname(config.devices_output_path), exist_ok=True)
    os.makedirs(os.path.dirname(config.messages_output_path), exist_ok=True)

    with open(config.devices_output_path, 'w', encoding='utf-8') as f:
        json.dump(devices, f, indent=2)
    with open(config.messages_output_path, 'w', encoding='utf-8') as f:
        json.dump(messages, f, indent=2)

    print(f"Wygenerowano {len(devices)} urzadzen -> {config.devices_output_path}")
    print(f"Wygenerowano {len(messages)} wiadomosci indywidualnych "
          f"(pelny graf {config.device_count}x{config.device_count - 1}) -> {config.messages_output_path}")
    print(f"Pliki trasy zapisano w {config.routes_output_dir}/")


if __name__ == "__main__":
    main()
