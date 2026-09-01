#simulation.py
import heapq
import math
from device import Device
from jsonUtils import readJsonFromFile


class Simulation:

    def __init__(self):
        #each device is stored under its address, name also can be a good option
        self.devices = {}


    def printDevices(self):
        for id, device in self.devices.items():
            print("Device with address: ", id)
            device.print()
            print("\n")


    def printDevicesCoordinates(self):
        for id, device in self.devices.items():
            device.printCoordinates()


    def addDevicesFromFile(self, devicesFilePath, messagesFilePath):
        devicesJson = readJsonFromFile(devicesFilePath)
        messages = readJsonFromFile(messagesFilePath)

        groupedMessages = {}

        for message in messages:
            sender = message["senderAddress"]

            if sender not in groupedMessages:
                groupedMessages[sender] = []

            heapq.heappush(
                groupedMessages[sender],
                (message["timeAppearing"], message)
            )

        for deviceData in devicesJson:
            routeFilePath = deviceData['routeFilePath']
            routeJson = readJsonFromFile(routeFilePath)

            if deviceData['address'] not in groupedMessages:
                groupedMessages[deviceData['address']] = []

            device = Device(
                address = deviceData['address'],
                groupAddress = deviceData['groupAddress'],
                speed = deviceData['speed'],
                availableMemory = deviceData['availableMemory'],
                batteryCapacity = deviceData['batteryCapacity'],
                radioOffPowerConsumption = deviceData['radioOffPowerConsumption'],
                sendingPowerConsumption = deviceData['sendingPowerConsumption'],
                receivingPowerConsumption = deviceData['receivingPowerConsumption'],
                radioRange = deviceData['radioRange'],
                scanInterval = deviceData['scanInterval'],
                scanDuration = deviceData['scanDuration'],
                advertisingInterval = deviceData['advertisingInterval'],
                routePoints = routeJson['route'],
                messagesToSend = groupedMessages[deviceData['address']],
                verticeNumber=0,
                edgePosition=0
            )

            self.devices[device.address] = device


    #moves all devices to locations which they reach after time slice
    def moveAll(self, time):
        for device in self.devices.values():
            device.move(time)

    def getDeviceById(self, id):
        return self.devices[id]


    def findFirstContactInterval(self, deviceA, deviceB, a, b):
        """
        Zwraca krotkę (c, d) określającą pierwszy spójny przedział w [a, b],
        w którym urządzenia są w zasięgu. Zwraca (None, None) jeśli kontaktu brak.
        Zakłada, że wywołujemy to w momencie, gdy urządzenia w symulacji stoją na czasie 'a'.
        """
        # Obowiązuje mniejszy z zasięgów
        maxDist = min(deviceA.radioRange, deviceB.radioRange)
        maxDistSq = maxDist ** 2

        trajA = deviceA.getTrajectory(a, b)
        trajB = deviceB.getTrajectory(a, b)

        c, d = None, None

        def formatResult(resC, resD):
            if resC is None:
                return None, None
            # Doklejanie do krawędzi przedziału (z tolerancją na błędy zmiennoprzecinkowe)
            if abs(resC - a) < 1e-4: resC = a
            if abs(resD - b) < 1e-4: resD = b
            return resC, resD

        i, j = 0, 0
        while i < len(trajA) and j < len(trajB):
            segA = trajA[i]
            segB = trajB[j]

            # Wyznaczamy część wspólną czasu obu segmentów
            tStart = max(segA["tStart"], segB["tStart"])
            tEnd = min(segA["tEnd"], segB["tEnd"])

            if tStart < tEnd:
                dtOverlap = (tEnd - tStart) / 1000.0  # w sekundach

                # Prędkości na osiach X i Y (m/s)
                durA = (segA["tEnd"] - segA["tStart"]) / 1000.0
                vAx = (segA["pEnd"][0] - segA["pStart"][0]) / durA if durA > 1e-6 else 0
                vAy = (segA["pEnd"][1] - segA["pStart"][1]) / durA if durA > 1e-6 else 0

                durB = (segB["tEnd"] - segB["tStart"]) / 1000.0
                vBx = (segB["pEnd"][0] - segB["pStart"][0]) / durB if durB > 1e-6 else 0
                vBy = (segB["pEnd"][1] - segB["pStart"][1]) / durB if durB > 1e-6 else 0

                # Pozycje urządzeń na początku wspólnego okna czasowego (tStart)
                offA = (tStart - segA["tStart"]) / 1000.0
                pAt0x = segA["pStart"][0] + vAx * offA
                pAt0y = segA["pStart"][1] + vAy * offA

                offB = (tStart - segB["tStart"]) / 1000.0
                pBt0x = segB["pStart"][0] + vBx * offB
                pBt0y = segB["pStart"][1] + vBy * offB

                # Zmienne do równania kwadratowego kwadratu odległości: A*t^2 + B*t + C <= maxDistSq
                dpX, dpY = pAt0x - pBt0x, pAt0y - pBt0y
                dvX, dvY = vAx - vBx, vAy - vBy

                aCoeff = dvX ** 2 + dvY ** 2
                bCoeff = 2 * (dpX * dvX + dpY * dvY)
                cCoeff = dpX ** 2 + dpY ** 2

                if aCoeff == 0:  # Urządzenia poruszają się z tą samą prędkością i w tym samym kierunku (lub stoją)
                    if cCoeff <= maxDistSq:
                        if c is None: c = tStart
                        d = tEnd
                    else:
                        if c is not None: return formatResult(c, d)
                else:
                    delta = bCoeff ** 2 - 4 * aCoeff * (cCoeff - maxDistSq)

                    if delta >= 0:
                        sqrtDelta = math.sqrt(delta)
                        t1 = (-bCoeff - sqrtDelta) / (2 * aCoeff)
                        t2 = (-bCoeff + sqrtDelta) / (2 * aCoeff)

                        validTIn = max(0, min(t1, t2))
                        validTOut = min(dtOverlap, max(t1, t2))

                        # Jeśli przedział znajduje się wewnątrz naszego okna overlap
                        if validTIn <= validTOut and validTIn <= dtOverlap and validTOut >= 0:
                            actualTIn = tStart + validTIn * 1000.0
                            actualTOut = tStart + validTOut * 1000.0

                            if c is None:
                                c = actualTIn
                                d = actualTOut
                            else:
                                # Czy jesteśmy spójni czasowo z poprzednim odcinkiem? (zabezpieczenie float)
                                if abs(actualTIn - tStart) < 1e-4:
                                    d = actualTOut
                                else:
                                    return formatResult(c, d)  # Wykryto przerwę, zwracamy pierwszy spójny

                            # Jeśli wyszliśmy z zasięgu jeszcze przed końcem tego odcinka, to koniec
                            if validTOut < dtOverlap - 1e-5:
                                return formatResult(c, d)
                        else:
                            if c is not None: return formatResult(c, d)
                    else:
                        if c is not None: return formatResult(c, d)

            # Przesuwamy wskaźnik tego segmentu, który kończy się szybciej
            if segA["tEnd"] < segB["tEnd"]:
                i += 1
            else:
                j += 1

        return formatResult(c, d)


    def areDevicesInRadioRange(self, device1, device2, baseTime, targetTime):
        """
        Zwraca true, jeśli urządzenia znajdują się w zasięgu w konkretnym momencie (targetTime).
        Stan urządzeń jest traktowany jako ich pozycje w czasie baseTime.
        """
        range_min = min(device1.radioRange, device2.radioRange)
        timeDelta = targetTime - baseTime
        device1Coordinates = device1.getCoordinatesAt(timeDelta)
        device2Coordinates = device2.getCoordinatesAt(timeDelta)

        distance = math.sqrt(
            pow(device2Coordinates[0] - device1Coordinates[0], 2) + pow(device2Coordinates[1] - device1Coordinates[1],
                                                                        2))
        return distance <= range_min


    def findContactTimestamps(self, advertisingDevice, scanningDevice, begin, end):
        adv_interval = advertisingDevice.advertisingInterval
        scan_interval = scanningDevice.scanInterval
        scan_duration = scanningDevice.scanDuration

        timestamps = []

        if adv_interval <= 0:
            return timestamps

        k = math.ceil(begin / adv_interval)
        t = k * adv_interval

        while t <= end:
            time_in_scan_cycle = t % scan_interval

            if time_in_scan_cycle <= scan_duration:
                if self.areDevicesInRadioRange(advertisingDevice, scanningDevice, begin, t):
                    timestamps.append(t)

            t += adv_interval

        return timestamps
