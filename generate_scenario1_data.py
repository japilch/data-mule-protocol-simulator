#generate_scenario1_data.py
#scenariusz 1: deviceCount urzadzen o jednakowym zasiegu/pamieci/predkosci, poruszajacych sie w pelni
#chaotycznie (losowana jest liczba punktow trasy, a potem kazdy z nich niezaleznie, z jednakowym
#prawdopodobienstwem na calym obszarze - bez "korytarzy" jak w generate_test_data.py) po obszarze
#areaWidthM x areaHeightM. Kazde urzadzenie wysyla rowno jedna wiadomosc indywidualna do kazdego
#innego urzadzenia (pelny skierowany graf par, bez wiadomosci grupowych) - wszystkie dostepne od t=0.
#Parametry do skonfigurowania sa w klasie Config nizej.
import json
import os
import random
from dataclasses import dataclass


@dataclass
class Config:
    seed: int = 42  # ustaw na None, aby kazde uruchomienie dawalo inne dane

    deviceCount: int = 50

    # obszar, po ktorym poruszaja sie urzadzenia (metry) - ruch w pelni chaotyczny, bez korytarzy
    areaWidthM: float = 2000
    areaHeightM: float = 2000
    minWaypointsPerRoute: int = 4
    maxWaypointsPerRoute: int = 10

    # wartosci wspolne dla wszystkich urzadzen (nielosowane - scenariusz okresla je jako stale)
    speedMps: float = 10
    radioRangeM: float = 50
    availableMemoryKb: int = 1500  # Simulation.addDevicesFromFile przelicza na bajty (*1000)

    # jedyny parametr losowany per urzadzenie - predkosc transferu
    transferSpeedMinKbps: float = 120
    transferSpeedMaxKbps: float = 150

    # nieokreslone w scenariuszu - te samo zakresy, co w generate_test_data.py
    scanIntervalMinMs: int = 100
    scanIntervalMaxMs: int = 1000
    scanDurationFractionMin: float = 0.1  # scanDuration jako fragment scanInterval
    scanDurationFractionMax: float = 0.5
    advertisingIntervalMinMs: int = 100
    advertisingIntervalMaxMs: int = 1000

    batteryCapacityMinUah: int = 500000
    batteryCapacityMaxUah: int = 3000000
    radioOffConsumptionMin: float = 0.05
    radioOffConsumptionMax: float = 0.3
    sendingConsumptionMin: float = 6.0
    sendingConsumptionMax: float = 15.0
    receivingConsumptionMin: float = 3.0
    receivingConsumptionMax: float = 8.0

    minMessageLengthBytes: int = 500
    maxMessageLengthBytes: int = 1000

    devicesOutputPath: str = "data/devices/scenario1_devices.json"
    messagesOutputPath: str = "data/messages/scenario1_messages.json"
    routesOutputDir: str = "data/routes/scenario1"


#kbps (kilobity/s, tj. *1000* bitow/s) -> bajty/ms, w ktorych faktycznie wyrazone jest pole
#transferSpeed (patrz Simulation.calculateTransmissionTime: dlugosc w bajtach / transferSpeed = czas w ms)
def kbpsToBytesPerMs(kbps):
    return kbps / 8.0


#losowa liczba punktow trasy, a potem kazdy z nich niezaleznie i z jednakowym prawdopodobienstwem na
#calym obszarze - w pelni chaotyczny ruch, bez nakierowania na jakiekolwiek wspolne "korytarze"
def generateRoutePoints(rng, config):
    waypointCount = rng.randint(config.minWaypointsPerRoute, config.maxWaypointsPerRoute)
    return [
        [round(rng.uniform(0, config.areaWidthM), 1), round(rng.uniform(0, config.areaHeightM), 1)]
        for _ in range(waypointCount)
    ]


def generateDevices(rng, config):
    deviceAddresses = list(range(1, config.deviceCount + 1))
    os.makedirs(config.routesOutputDir, exist_ok=True)

    devices = []
    for address in deviceAddresses:
        routePoints = generateRoutePoints(rng, config)
        routeFilePath = f"{config.routesOutputDir}/route_device_{address}.json"
        with open(routeFilePath, 'w', encoding='utf-8') as f:
            json.dump({"route": routePoints}, f, indent=2)

        scanInterval = rng.randint(config.scanIntervalMinMs, config.scanIntervalMaxMs)
        scanDurationFraction = rng.uniform(config.scanDurationFractionMin, config.scanDurationFractionMax)

        devices.append({
            "address": address,
            "groupAddress": address,  # nieuzywane w tym scenariuszu - sa tylko wiadomosci indywidualne
            "routeFilePath": routeFilePath,
            "speed": config.speedMps,
            "availableMemory": config.availableMemoryKb,
            "batteryCapacity": rng.randint(config.batteryCapacityMinUah, config.batteryCapacityMaxUah),
            "radioOffPowerConsumption": round(rng.uniform(config.radioOffConsumptionMin, config.radioOffConsumptionMax), 3),
            "sendingPowerConsumption": round(rng.uniform(config.sendingConsumptionMin, config.sendingConsumptionMax), 2),
            "receivingPowerConsumption": round(rng.uniform(config.receivingConsumptionMin, config.receivingConsumptionMax), 2),
            "radioRange": config.radioRangeM,
            "scanInterval": scanInterval,
            "scanDuration": max(1, round(scanInterval * scanDurationFraction)),
            "advertisingInterval": rng.randint(config.advertisingIntervalMinMs, config.advertisingIntervalMaxMs),
            "transferSpeed": round(kbpsToBytesPerMs(rng.uniform(config.transferSpeedMinKbps, config.transferSpeedMaxKbps)), 3),
        })

    return devices, deviceAddresses


#kazde urzadzenie wysyla rowno jedna wiadomosc indywidualna do kazdego innego urzadzenia (pelny,
#skierowany graf par) - wszystkie dostepne od t=0, bez wiadomosci grupowych
def generateMessages(rng, config, deviceAddresses):
    messages = []
    for senderAddress in deviceAddresses:
        for recipientAddress in deviceAddresses:
            if recipientAddress == senderAddress:
                continue
            messages.append({
                "senderAddress": senderAddress,
                "recipientAddress": recipientAddress,
                "isRecipientGroup": False,
                "availableFrom": 0,
                "length": rng.randint(config.minMessageLengthBytes, config.maxMessageLengthBytes),
            })

    return messages


def main():
    config = Config()
    rng = random.Random(config.seed)

    devices, deviceAddresses = generateDevices(rng, config)
    messages = generateMessages(rng, config, deviceAddresses)

    os.makedirs(os.path.dirname(config.devicesOutputPath), exist_ok=True)
    os.makedirs(os.path.dirname(config.messagesOutputPath), exist_ok=True)

    with open(config.devicesOutputPath, 'w', encoding='utf-8') as f:
        json.dump(devices, f, indent=2)
    with open(config.messagesOutputPath, 'w', encoding='utf-8') as f:
        json.dump(messages, f, indent=2)

    print(f"Wygenerowano {len(devices)} urzadzen -> {config.devicesOutputPath}")
    print(f"Wygenerowano {len(messages)} wiadomosci indywidualnych "
          f"(pelny graf {config.deviceCount}x{config.deviceCount - 1}) -> {config.messagesOutputPath}")
    print(f"Pliki trasy zapisano w {config.routesOutputDir}/")


if __name__ == "__main__":
    main()
