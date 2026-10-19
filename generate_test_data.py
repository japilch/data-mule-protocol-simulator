#generate_test_data.py
#generuje komplet danych testowych (devices, messages, routes) dla zadanego scenariusza:
#wiele urzadzen poruszajacych sie po obszarze, z czestymi spotkaniami i wiadomosciami
#indywidualnymi/grupowymi o zroznicowanej dlugosci. Wszystkie parametry do skonfigurowania
#znajduja sie w klasie Config nizej - edytuj je i uruchom skrypt, aby wygenerowac nowy zestaw.
import json
import math
import os
import random
from dataclasses import dataclass


@dataclass
class Config:
    seed: int = 42  # ustaw na None, aby kazde uruchomienie dawalo inne dane

    deviceCount: int = 100
    groupCount: int = 10  # grupy sa przydzielane urzadzeniom w rownych, losowo wymieszanych porcjach
    messageCount: int = 200

    # obszar, po ktorym poruszaja sie urzadzenia (metry)
    areaWidthM: float = 15000
    areaHeightM: float = 15000

    # trasy sa losowe, ale z zachowaniem "korytarzy": corridorCount wspolnych punktow
    # kotwiczacych jest dzielonych przez wszystkie urzadzenia, co zwieksza szanse na spotkania
    # mimo w pelni losowego ruchu
    # jitter musi byc rzedu wielkosci radioRange (a nie calego obszaru), inaczej "korytarz" tylko
    # zgrubnie zbliza urzadzenia (na setki metrow), a nie wprowadza ich faktycznie w zasieg radiowy
    corridorCount: int = 5
    corridorJitterM: float = 150  # maksymalne odchylenie punktu trasy od kotwicy korytarza
    corridorWaypointProbability: float = 0.85  # szansa, ze dany punkt trasy bedzie przy korytarzu, a nie w pelni losowy
    minWaypointsPerRoute: int = 6
    maxWaypointsPerRoute: int = 14

    speedMinMps: float = 0.8
    speedMaxMps: float = 2.5

    radioRangeMinM: float = 50
    radioRangeMaxM: float = 150

    scanIntervalMinMs: int = 100
    scanIntervalMaxMs: int = 1000
    scanDurationFractionMin: float = 0.1  # scanDuration jako fragment scanInterval
    scanDurationFractionMax: float = 0.5

    advertisingIntervalMinMs: int = 100
    advertisingIntervalMaxMs: int = 1000

    availableMemoryMinKb: int = 1000
    availableMemoryMaxKb: int = 8000

    batteryCapacityMinUah: int = 500000
    batteryCapacityMaxUah: int = 3000000

    radioOffConsumptionMin: float = 0.05
    radioOffConsumptionMax: float = 0.3
    sendingConsumptionMin: float = 6.0
    sendingConsumptionMax: float = 15.0
    receivingConsumptionMin: float = 3.0
    receivingConsumptionMax: float = 8.0

    transferSpeedMinKbps: int = 60000
    transferSpeedMaxKbps: int = 120000

    individualMessageRatio: float = 0.7  # pozostale wiadomosci sa adresowane do grup
    minMessageLengthBytes: int = 20
    maxMessageLengthBytes: int = 2000

    # availableFrom wiadomosci jest losowany rownomiernie w [0, simulationDurationS*messageTimeWindowFraction],
    # a nie na calej dlugosci symulacji - wiadomosci maja wiec zostac zglaszane glownie na starcie,
    # zostawiajac reszte czasu symulacji na ich dostarczenie i potwierdzenie
    simulationDurationS: int = 7200
    messageTimeWindowFraction: float = 0.3

    devicesOutputPath: str = "data/devices/devices_generated.json"
    messagesOutputPath: str = "data/messages/messages_generated.json"
    routesOutputDir: str = "data/routes/generated"


def generateCorridorAnchors(rng, config):
    return [
        [rng.uniform(0, config.areaWidthM), rng.uniform(0, config.areaHeightM)]
        for _ in range(config.corridorCount)
    ]


def generateRoutePoints(rng, config, corridorAnchors):
    waypointCount = rng.randint(config.minWaypointsPerRoute, config.maxWaypointsPerRoute)
    points = []

    for _ in range(waypointCount):
        if rng.random() < config.corridorWaypointProbability:
            anchorX, anchorY = rng.choice(corridorAnchors)
            x = anchorX + rng.uniform(-config.corridorJitterM, config.corridorJitterM)
            y = anchorY + rng.uniform(-config.corridorJitterM, config.corridorJitterM)
        else:
            x = rng.uniform(0, config.areaWidthM)
            y = rng.uniform(0, config.areaHeightM)

        x = min(max(x, 0), config.areaWidthM)
        y = min(max(y, 0), config.areaHeightM)
        points.append([round(x, 1), round(y, 1)])

    return points


def assignGroups(rng, config, deviceAddresses):
    shuffledAddresses = deviceAddresses[:]
    rng.shuffle(shuffledAddresses)

    groupByAddress = {}
    for index, address in enumerate(shuffledAddresses):
        groupByAddress[address] = (index % config.groupCount) + 1

    return groupByAddress


def generateDevices(rng, config, corridorAnchors):
    deviceAddresses = list(range(1, config.deviceCount + 1))
    groupByAddress = assignGroups(rng, config, deviceAddresses)

    os.makedirs(config.routesOutputDir, exist_ok=True)

    devices = []
    for address in deviceAddresses:
        routePoints = generateRoutePoints(rng, config, corridorAnchors)
        routeFilePath = f"{config.routesOutputDir}/route_device_{address}.json"
        with open(routeFilePath, 'w', encoding='utf-8') as f:
            json.dump({"route": routePoints}, f, indent=2)

        scanInterval = rng.randint(config.scanIntervalMinMs, config.scanIntervalMaxMs)
        scanDurationFraction = rng.uniform(config.scanDurationFractionMin, config.scanDurationFractionMax)

        devices.append({
            "address": address,
            "groupAddress": groupByAddress[address],
            "routeFilePath": routeFilePath,
            "speed": round(rng.uniform(config.speedMinMps, config.speedMaxMps), 2),
            "availableMemory": rng.randint(config.availableMemoryMinKb, config.availableMemoryMaxKb),
            "batteryCapacity": rng.randint(config.batteryCapacityMinUah, config.batteryCapacityMaxUah),
            "radioOffPowerConsumption": round(rng.uniform(config.radioOffConsumptionMin, config.radioOffConsumptionMax), 3),
            "sendingPowerConsumption": round(rng.uniform(config.sendingConsumptionMin, config.sendingConsumptionMax), 2),
            "receivingPowerConsumption": round(rng.uniform(config.receivingConsumptionMin, config.receivingConsumptionMax), 2),
            "radioRange": round(rng.uniform(config.radioRangeMinM, config.radioRangeMaxM), 1),
            "scanInterval": scanInterval,
            "scanDuration": max(1, round(scanInterval * scanDurationFraction)),
            "advertisingInterval": rng.randint(config.advertisingIntervalMinMs, config.advertisingIntervalMaxMs),
            "transferSpeed": rng.randint(config.transferSpeedMinKbps, config.transferSpeedMaxKbps),
        })

    return devices, deviceAddresses, sorted(set(groupByAddress.values()))


def generateMessages(rng, config, deviceAddresses, groupAddresses):
    timeWindowMs = config.simulationDurationS * 1000 * config.messageTimeWindowFraction

    messages = []
    for _ in range(config.messageCount):
        senderAddress = rng.choice(deviceAddresses)
        isRecipientGroup = rng.random() >= config.individualMessageRatio

        if isRecipientGroup:
            recipientAddress = rng.choice(groupAddresses)
        else:
            recipientAddress = rng.choice([a for a in deviceAddresses if a != senderAddress])

        messages.append({
            "senderAddress": senderAddress,
            "recipientAddress": recipientAddress,
            "isRecipientGroup": isRecipientGroup,
            "availableFrom": round(rng.uniform(0, timeWindowMs)),
            "length": rng.randint(config.minMessageLengthBytes, config.maxMessageLengthBytes),
        })

    return messages


def main():
    config = Config()
    rng = random.Random(config.seed)

    corridorAnchors = generateCorridorAnchors(rng, config)
    devices, deviceAddresses, groupAddresses = generateDevices(rng, config, corridorAnchors)
    messages = generateMessages(rng, config, deviceAddresses, groupAddresses)

    os.makedirs(os.path.dirname(config.devicesOutputPath), exist_ok=True)
    os.makedirs(os.path.dirname(config.messagesOutputPath), exist_ok=True)

    with open(config.devicesOutputPath, 'w', encoding='utf-8') as f:
        json.dump(devices, f, indent=2)
    with open(config.messagesOutputPath, 'w', encoding='utf-8') as f:
        json.dump(messages, f, indent=2)

    individualCount = sum(1 for m in messages if not m["isRecipientGroup"])
    print(f"Wygenerowano {len(devices)} urzadzen w {len(groupAddresses)} grupach -> {config.devicesOutputPath}")
    print(f"Wygenerowano {len(messages)} wiadomosci ({individualCount} indywidualnych, "
          f"{len(messages) - individualCount} grupowych) -> {config.messagesOutputPath}")
    print(f"Pliki trasy zapisano w {config.routesOutputDir}/")


if __name__ == "__main__":
    main()
