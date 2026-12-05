"""Generates sample input data (devices, messages, routes) used by application.py.

Many devices move over the area with frequent meetings and send individual and group messages of
varying length. Parameters are set in Config.
"""
import json
import os
import random
from dataclasses import dataclass


@dataclass
class Config:
    seed: int = 42  # None gives different data on every run

    device_count: int = 100
    group_count: int = 10  # devices are assigned to groups in equal, shuffled portions
    message_count: int = 200

    # area in metres
    area_width_m: float = 15000
    area_height_m: float = 15000

    # routes are random, but most waypoints lie near one of corridor_count shared anchors, which makes
    # meetings more likely; the jitter must be comparable to the radio range to bring devices within range
    corridor_count: int = 5
    corridor_jitter_m: float = 150  # maximum distance of a waypoint from its anchor
    corridor_waypoint_probability: float = 0.85  # probability that a waypoint lies near an anchor
    min_waypoints_per_route: int = 6
    max_waypoints_per_route: int = 14

    speed_min_mps: float = 0.8
    speed_max_mps: float = 2.5

    radio_range_min_m: float = 50
    radio_range_max_m: float = 150

    scan_interval_min_ms: int = 100
    scan_interval_max_ms: int = 1000
    scan_duration_fraction_min: float = 0.1  # scan_duration as a fraction of scan_interval
    scan_duration_fraction_max: float = 0.5

    advertising_interval_min_ms: int = 100
    advertising_interval_max_ms: int = 1000

    available_memory_min_kb: int = 1000
    available_memory_max_kb: int = 8000

    battery_capacity_min_uah: int = 500000
    battery_capacity_max_uah: int = 3000000

    radio_off_consumption_min: float = 0.05
    radio_off_consumption_max: float = 0.3
    sending_consumption_min: float = 6.0
    sending_consumption_max: float = 15.0
    receiving_consumption_min: float = 3.0
    receiving_consumption_max: float = 8.0

    transfer_speed_min_kbps: int = 60000
    transfer_speed_max_kbps: int = 120000

    individual_message_ratio: float = 0.7  # the remaining messages are addressed to groups
    min_message_length_bytes: int = 20
    max_message_length_bytes: int = 2000

    # availableFrom is drawn uniformly from the first message_time_window_fraction of the simulation,
    # leaving the rest of the time for delivery and acknowledgement
    simulation_duration_s: int = 7200
    message_time_window_fraction: float = 0.3

    devices_output_path: str = "data/devices/devices_generated.json"
    messages_output_path: str = "data/messages/messages_generated.json"
    routes_output_dir: str = "data/routes/generated"


def generate_corridor_anchors(rng, config):
    return [
        [rng.uniform(0, config.area_width_m), rng.uniform(0, config.area_height_m)]
        for _ in range(config.corridor_count)
    ]


def generate_route_points(rng, config, corridor_anchors):
    waypoint_count = rng.randint(config.min_waypoints_per_route, config.max_waypoints_per_route)
    points = []

    for _ in range(waypoint_count):
        if rng.random() < config.corridor_waypoint_probability:
            anchor_x, anchor_y = rng.choice(corridor_anchors)
            x = anchor_x + rng.uniform(-config.corridor_jitter_m, config.corridor_jitter_m)
            y = anchor_y + rng.uniform(-config.corridor_jitter_m, config.corridor_jitter_m)
        else:
            x = rng.uniform(0, config.area_width_m)
            y = rng.uniform(0, config.area_height_m)

        x = min(max(x, 0), config.area_width_m)
        y = min(max(y, 0), config.area_height_m)
        points.append([round(x, 1), round(y, 1)])

    return points


def assign_groups(rng, config, device_addresses):
    shuffled_addresses = device_addresses[:]
    rng.shuffle(shuffled_addresses)

    group_by_address = {}
    for index, address in enumerate(shuffled_addresses):
        group_by_address[address] = (index % config.group_count) + 1

    return group_by_address


def generate_devices(rng, config, corridor_anchors):
    device_addresses = list(range(1, config.device_count + 1))
    group_by_address = assign_groups(rng, config, device_addresses)

    os.makedirs(config.routes_output_dir, exist_ok=True)

    devices = []
    for address in device_addresses:
        route_points = generate_route_points(rng, config, corridor_anchors)
        route_file_path = f"{config.routes_output_dir}/route_device_{address}.json"
        with open(route_file_path, 'w', encoding='utf-8') as f:
            json.dump({"route": route_points}, f, indent=2)

        scan_interval = rng.randint(config.scan_interval_min_ms, config.scan_interval_max_ms)
        scan_duration_fraction = rng.uniform(config.scan_duration_fraction_min, config.scan_duration_fraction_max)

        devices.append({
            "address": address,
            "groupAddress": group_by_address[address],
            "routeFilePath": route_file_path,
            "speed": round(rng.uniform(config.speed_min_mps, config.speed_max_mps), 2),
            "availableMemory": rng.randint(config.available_memory_min_kb, config.available_memory_max_kb),
            "batteryCapacity": rng.randint(config.battery_capacity_min_uah, config.battery_capacity_max_uah),
            "radioOffPowerConsumption": round(rng.uniform(config.radio_off_consumption_min, config.radio_off_consumption_max), 3),
            "sendingPowerConsumption": round(rng.uniform(config.sending_consumption_min, config.sending_consumption_max), 2),
            "receivingPowerConsumption": round(rng.uniform(config.receiving_consumption_min, config.receiving_consumption_max), 2),
            "radioRange": round(rng.uniform(config.radio_range_min_m, config.radio_range_max_m), 1),
            "scanInterval": scan_interval,
            "scanDuration": max(1, round(scan_interval * scan_duration_fraction)),
            "advertisingInterval": rng.randint(config.advertising_interval_min_ms, config.advertising_interval_max_ms),
            "transferSpeed": rng.randint(config.transfer_speed_min_kbps, config.transfer_speed_max_kbps),
        })

    return devices, device_addresses, sorted(set(group_by_address.values()))


def generate_messages(rng, config, device_addresses, group_addresses):
    time_window_ms = config.simulation_duration_s * 1000 * config.message_time_window_fraction

    messages = []
    for _ in range(config.message_count):
        sender_address = rng.choice(device_addresses)
        is_recipient_group = rng.random() >= config.individual_message_ratio

        if is_recipient_group:
            recipient_address = rng.choice(group_addresses)
        else:
            recipient_address = rng.choice([a for a in device_addresses if a != sender_address])

        messages.append({
            "senderAddress": sender_address,
            "recipientAddress": recipient_address,
            "isRecipientGroup": is_recipient_group,
            "availableFrom": round(rng.uniform(0, time_window_ms)),
            "length": rng.randint(config.min_message_length_bytes, config.max_message_length_bytes),
        })

    return messages


def main():
    config = Config()
    rng = random.Random(config.seed)

    corridor_anchors = generate_corridor_anchors(rng, config)
    devices, device_addresses, group_addresses = generate_devices(rng, config, corridor_anchors)
    messages = generate_messages(rng, config, device_addresses, group_addresses)

    os.makedirs(os.path.dirname(config.devices_output_path), exist_ok=True)
    os.makedirs(os.path.dirname(config.messages_output_path), exist_ok=True)

    with open(config.devices_output_path, 'w', encoding='utf-8') as f:
        json.dump(devices, f, indent=2)
    with open(config.messages_output_path, 'w', encoding='utf-8') as f:
        json.dump(messages, f, indent=2)

    individual_count = sum(1 for m in messages if not m["isRecipientGroup"])
    print(f"Wygenerowano {len(devices)} urzadzen w {len(group_addresses)} grupach -> {config.devices_output_path}")
    print(f"Wygenerowano {len(messages)} wiadomosci ({individual_count} indywidualnych, "
          f"{len(messages) - individual_count} grupowych) -> {config.messages_output_path}")
    print(f"Pliki trasy zapisano w {config.routes_output_dir}/")


if __name__ == "__main__":
    main()
