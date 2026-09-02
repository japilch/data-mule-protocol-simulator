import math


class Device:
    def __init__(self,
                 address,
                 groupAddress,
                 speed,  # in meters per second
                 availableMemory,  # in kilobytes
                 batteryCapacity,  # in microamperehours
                 radioOffPowerConsumption,  # in microamperehours
                 sendingPowerConsumption,  # in microamperehours
                 receivingPowerConsumption,  # in microamperehours
                 radioRange,  # in meters
                 scanInterval,
                 scanDuration,
                 advertisingInterval,
                 routePoints,
                 packets,
                 transferSpeed,
                 verticeNumber=0,
                 edgePosition=0,
                 ):
        self.address = address
        self.groupAddress = groupAddress
        self.speed = speed
        self.availableMemory = availableMemory
        self.batteryCapacity = batteryCapacity
        self.radioOffPowerConsumption = radioOffPowerConsumption
        self.sendingPowerConsumption = sendingPowerConsumption
        self.receivingPowerConsumption = receivingPowerConsumption
        self.scanInterval = scanInterval
        self.scanDuration = scanDuration
        self.advertisingInterval = advertisingInterval
        self.radioRange = radioRange
        self.routePoints = routePoints
        self.packets = packets
        self.transferSpeed = transferSpeed
        self.verticeNumber = verticeNumber
        self.edgePosition = edgePosition
        self.busyUntil = -1
        self.packets = []

    def _advance(self, vNum, ePos, timeDelta):
        """
        POMOCNICZA METODA WSPÓLNA: Symuluje przemieszczenie z podanego punktu (vNum, ePos)
        przez określony czas (timeDelta w milisekundach) i zwraca nową parę (vNum, ePos)
        bez modyfikowania stanu obiektu.
        """
        if timeDelta <= 0:
            return vNum, ePos

        reachableDistance = self.speed * timeDelta / 1000.0

        while reachableDistance > 0:
            nextVNum = (vNum + 1) % len(self.routePoints)
            p1 = self.routePoints[vNum]
            p2 = self.routePoints[nextVNum]

            edgeLength = math.sqrt(pow((p2[0] - p1[0]), 2) + pow((p2[1] - p1[1]), 2))
            distanceLeft = edgeLength * (1.0 - ePos)

            if reachableDistance >= distanceLeft:
                reachableDistance -= distanceLeft
                vNum = nextVNum
                ePos = 0.0
            else:
                ePos += (reachableDistance / edgeLength) if edgeLength > 0 else 0
                reachableDistance = 0

        return vNum, ePos

    def _get_coordinates_at_position(self, vNum, ePos):
        """
        POMOCNICZA METODA WSPÓLNA: Wylicza współrzędne [x, y] dla konkretnego vNum i ePos.
        """
        nextVerticeNumber = (vNum + 1) % len(self.routePoints)
        xVector = self.routePoints[nextVerticeNumber][0] - self.routePoints[vNum][0]
        yVector = self.routePoints[nextVerticeNumber][1] - self.routePoints[vNum][1]
        return [
            self.routePoints[vNum][0] + xVector * ePos,
            self.routePoints[vNum][1] + yVector * ePos
        ]

    def move(self, time):
        """
        Przesuwa urządzenie o zadany czas, aktualizując jego stan wewnętrzny.
        Teraz korzysta bezpośrednio z _advance.
        """
        self.verticeNumber, self.edgePosition = self._advance(
            self.verticeNumber, self.edgePosition, time
        )

    def getCoordinates(self):
        """Zwraca obecne współrzędne urządzenia."""
        return self._get_coordinates_at_position(self.verticeNumber, self.edgePosition)

    def getCoordinatesAt(self, timeDelta):
        """
        Zwraca współrzędne, w których znajdzie się urządzenie za timeDelta milisekund,
        nie zmieniając jego faktycznego stanu.
        """
        vNum, ePos = self._advance(self.verticeNumber, self.edgePosition, timeDelta)
        return self._get_coordinates_at_position(vNum, ePos)

    def print(self):
        for variable, value in vars(self).items():
            print(f"{variable} = {value}")

    def printCoordinates(self):
        coordinates = self.getCoordinates()
        print("device ", self.address, "x: ", coordinates[0], "y: ", coordinates[1])

    def getTrajectory(self, startTime, endTime):
        """
        Zwraca listę odcinków czasowych, w których urządzenie porusza się po linii prostej.
        """
        trajectory = []
        vNum = self.verticeNumber
        ePos = self.edgePosition
        currentTime = startTime

        totalTimeMs = endTime - startTime
        reachableDistance = self.speed * totalTimeMs / 1000.0

        while reachableDistance > 0 and currentTime < endTime:
            nextVNum = (vNum + 1) % len(self.routePoints)
            p1 = self.routePoints[vNum]
            p2 = self.routePoints[nextVNum]

            edgeLength = math.hypot(p2[0] - p1[0], p2[1] - p1[1])
            distanceLeft = edgeLength * (1.0 - ePos)

            startX = p1[0] + (p2[0] - p1[0]) * ePos
            startY = p1[1] + (p2[1] - p1[1]) * ePos

            if reachableDistance >= distanceLeft:
                timeTaken = (distanceLeft / self.speed * 1000.0) if self.speed > 0 else 0
                segmentEndTime = min(currentTime + timeTaken, endTime)

                trajectory.append({
                    "tStart": currentTime,
                    "tEnd": segmentEndTime,
                    "pStart": (startX, startY),
                    "pEnd": p2
                })

                reachableDistance -= distanceLeft
                currentTime = segmentEndTime
                vNum = nextVNum
                ePos = 0.0
            else:
                timeTaken = (reachableDistance / self.speed * 1000.0) if self.speed > 0 else 0
                segmentEndTime = min(currentTime + timeTaken, endTime)

                ePos += (reachableDistance / edgeLength) if edgeLength > 0 else 0
                endX = p1[0] + (p2[0] - p1[0]) * ePos
                endY = p1[1] + (p2[1] - p1[1]) * ePos

                trajectory.append({
                    "tStart": currentTime,
                    "tEnd": segmentEndTime,
                    "pStart": (startX, startY),
                    "pEnd": (endX, endY)
                })

                reachableDistance = 0
                currentTime = segmentEndTime

        if currentTime < endTime:
            p1 = self.routePoints[vNum]
            p2 = self.routePoints[(vNum + 1) % len(self.routePoints)]
            x = p1[0] + (p2[0] - p1[0]) * ePos
            y = p1[1] + (p2[1] - p1[1]) * ePos
            trajectory.append({
                "tStart": currentTime,
                "tEnd": endTime,
                "pStart": (x, y),
                "pEnd": (x, y)
            })

        return trajectory


    def sortPacketsByAvailabilityTime(self):
        self.packets.sort(key=lambda packet: packet.availableFrom)

    def getPacketBySenderAndID(self, sender, ID):
        for packet in self.packets:
            if packet.senderAddress == sender and packet.ID == ID:
                return packet
        return None

    def getMemoryUsage(self, timeEnd):
        usage = 0
        for packet in self.packets:
            if packet.availableFrom <= timeEnd:
                usage+=packet.getTransmissionLength()

        return usage