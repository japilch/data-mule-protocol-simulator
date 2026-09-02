#simulation.py
import math
from device import Device
from jsonUtils import readJsonFromFile
from packet import Packet


class Simulation:

    def __init__(self):
        #each device is stored under its address, name also can be a good option
        self.devices = {}
        # these variables are meant to be stored in config file in te future
        self.initialMessageTokens = 16
        self.packetLengthLimit = 4986 #14 bytes are used for packet header


    def printDevices(self):
        for ID, device in self.devices.items():
            print("Device with address: ", ID)
            device.print()
            print("\n")


    def printDevicesCoordinates(self):
        for ID, device in self.devices.items():
            device.printCoordinates()


    def addDevicesFromFile(self, devicesFilePath, messagesFilePath):
        devicesJson = readJsonFromFile(devicesFilePath)
        messages = readJsonFromFile(messagesFilePath)

        groupedMessages = {}

        for message in messages:
            sender = message["senderAddress"]

            if sender not in groupedMessages:
                groupedMessages[sender] = []

            packet = Packet(
                senderAddress = message['senderAddress'],
                recipientAddress = message['recipientAddress'],
                isRecipientGroup = message['isRecipientGroup'],
                availableFrom = message['availableFrom'],
                tokensAmount = message['tokensAmount'],
                ID = message['id'],
                acknowledgements = message['acknowledgements'],
                length = message['length']
            )

            groupedMessages[sender].append(packet)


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
                transferSpeed = deviceData['transferSpeed'],
                routePoints = routeJson['route'],
                packets = groupedMessages[deviceData['address']],
                verticeNumber=0,
                edgePosition=0
            )

            device.sortPacketsByAvailabilityTime()
            ID = 1
            for packet in device.packets:
                packet.ID = ID
                ID += 1

            self.devices[device.address] = device


    #moves all devices to locations which they reach after time slice
    def moveAll(self, time):
        for device in self.devices.values():
            device.move(time)

    def getDeviceById(self, ID):
        return self.devices[ID]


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


    #returns duration of communication that device can send to otherDevice at given point in time
    def calculateFullCommunicationTime(self, advertisingDevice, scanningDevice, time):
        communicationLength = 3 #length of information packet is 3 bytes
        communicationSpeed = min(advertisingDevice.transferSpeed, scanningDevice.transferSpeed)

        advertisingDevice.sortPacketsByAvailabilityTime()

        #this variables allow to know, how many bytes should be subtracted and added to eachother, because this method does not sent packets, so after calling it state of devices is as it was before
        lengthSentFromAdvertiserToScanner = 0
        lengthSentFromScannerToAdvertiser = 0

        for packet in advertisingDevice.packets:
            if packet.availableFrom > time:
                break
            #by now there is no difference in treating packets addressed to device or group, but it should be introduced
            if packet.recipientAddress == scanningDevice.address or packet.recipientAddress == scanningDevice.groupAddress:
                communicationLength += packet.getTransmissionLength()
                lengthSentFromAdvertiserToScanner += packet.getTransmissionLength()
            #in this block we count length of information packet about messages which are not addressed to scanningDevice
            else:
                communicationLength += 6
                #w tym miejscu bede sprawdzal czy advertisingDevice ma pakiety, ktorych scanningDevice nie ma
                #kazdemu urzadzeniu trzeba dorobic funkcje, ktora zwraca, ile pamieci jest zajete, bo zrobie, ze urzadzenie bedzie przyjmowac wiadomosci nie do siebie tylko wtedy jesli starczy mu pamieci
                #poniewaz w tej funkcji liczacej czas komunikacja nie nastapila, to musze miec dodatkowy licznik na to, ile pamieci na to zeszlo
                #ale najpierw musze wiedziec, ile sumarycznie zostalo wyslane, zeby moc decydowac przy pomocy pamieci
                #musze tez wiedziec, czy urzadzenie juz posiada ten pakiet

        for packet in scanningDevice.packets:
            if packet.availableFrom > time:
                break
            if packet.recipientAddress == advertisingDevice.address or packet.recipientAddress == advertisingDevice.groupAddress:
                communicationLength += packet.getTransmissionLength()
                lengthSentFromScannerToAdvertiser += packet.getTransmissionLength()
            else:
                communicationLength += 6

        for packet in advertisingDevice.packets:
            if packet.availableFrom > time:
                break
            if scanningDevice.getPacketBySenderAndId(packet.senderAddress, packet.ID) is None:
                #in this if I check if scanningDevice will accept packet basing on memory usage
                if scanningDevice.getMemoryUsage() - lengthSentFromScannerToAdvertiser + lengthSentFromAdvertiserToScanner + packet.getTransmissionLength() <= scanningDevice.availableMemory:
                    communicationLength += packet.getTransmissionLength()

        for packet in scanningDevice.packets:
            if packet.availableFrom > time:
                break
            if advertisingDevice.getPacketBySenderAndId(packet.senderAddress, packet.ID) is None:
                if advertisingDevice.getMemoryUsage() - lengthSentFromAdvertiserToScanner + lengthSentFromScannerToAdvertiser + packet.getTransmissionLength() <= advertisingDevice.availableMemory:
                    communicationLength += packet.getTransmissionLength()

        return communicationLength/communicationSpeed



    #step is delta time
    def exchangeMessages(self, timeStart, step):
        timeEnd = timeStart + step
        contactPoints = []
        for advertisingDevice in self.devices:
            for scanningDevice in self.devices:
                if advertisingDevice is not scanningDevice:
                    timestamps = self.findContactTimestamps(advertisingDevice, scanningDevice, timeStart, timeEnd)
                    for timestamp in timestamps:
                        contactPoints.append((timestamp, advertisingDevice, scanningDevice))

        contactPoints.sort(key=lambda x: x[0])

        for contactPoint in contactPoints:
            timestamp = contactPoint[0]
            advertisingDevice = contactPoint[1]
            scanningDevice = contactPoint[2]
            if advertisingDevice.busyUntil < timestamp and scanningDevice.busy < timestamp:
                timeNeededForCommunication = self.calculateFullCommunicationTime(advertisingDevice, scanningDevice, timestamp)
                #due to the way findFirstContactInterval works, maybe a little bit longer interval should be provided?
                communicationInterval = self.findFirstContactInterval(advertisingDevice, scanningDevice, timestamp, timestamp+timeNeededForCommunication)
                timeAvailableForCommunication = communicationInterval[1] - communicationInterval[0]

                advertisingDevice.busyUntil = communicationInterval[1]
                scanningDevice.busyUntil = communicationInterval[1]

                if(timeNeededForCommunication >= timeAvailableForCommunication):
                    #here send all the messages between devices
                else:
                    #send in order step by step until time is exceeded


