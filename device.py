#device.py
import math

class Device:
    def __init__(self,
                 address,
                 groupAddress,
                 speed,                      #in meters per second
                 availableMemory,            #in kilobytes
                 batteryCapacity,            #in microamperehours
                 radioOffPowerConsumption,   #in microamperehours
                 sendingPowerConsumption,    #in microamperehours
                 receivingPowerConsumption,  #in microamperehours
                 radioRange,                 #in meters
                 scanInterval,
                 scanDuration,
                 advertisingInterval,
                 advertisingDuration,
                 routePoints,
                 messagesToSend,
                 verticeNumber=0,
                 edgePosition=0
                 ):
        self.address = address
        self.groupAddress = groupAddress
        self.speed = speed
        self.availableMemory = availableMemory
        self.batteryCapacity = batteryCapacity
        self.radioOffPowerConsumption = radioOffPowerConsumption
        self.sendingPowerConsumption = sendingPowerConsumption
        self.receivingPowerConsumption = receivingPowerConsumption
        self.scanInterval = scanInterval,
        self.scanDuration = scanDuration,
        self.advertisingInterval = advertisingInterval,
        self.advertisingDuration = advertisingDuration,
        self.radioRange = radioRange
        self.routePoints = routePoints
        self.messagesToSend = messagesToSend
        self.verticeNumber = verticeNumber
        self.edgePosition = edgePosition


    #moves device to a place it should be after time provided in miliseconds, can hop thorugh multiple waypoints
    def move(self, time):
        reachableDistance = self.speed * time / 1000.0

        while reachableDistance > 0:
            nextVerticeNumber = (self.verticeNumber + 1) % len(self.routePoints)
            p1 = self.routePoints[self.verticeNumber]
            p2 = self.routePoints[nextVerticeNumber]

            edgeLength = math.sqrt(pow((p2[0] - p1[0]), 2) + pow((p2[1] - p1[1]), 2))

            distanceLeftOnEdge = edgeLength * (1.0 - self.edgePosition)

            if reachableDistance >= distanceLeftOnEdge:
                reachableDistance -= distanceLeftOnEdge
                self.verticeNumber = nextVerticeNumber
                self.edgePosition = 0.0
            else:
                self.edgePosition = self.edgePosition + (reachableDistance / edgeLength) if edgeLength > 0 else 0
                reachableDistance = 0


    def getCoordinates(self):
        nextVerticeNumber = (self.verticeNumber + 1) % len(self.routePoints)
        xVector = self.routePoints[nextVerticeNumber][0] - self.routePoints[self.verticeNumber][0]
        yVector = self.routePoints[nextVerticeNumber][1] - self.routePoints[self.verticeNumber][1]
        return [self.routePoints[self.verticeNumber][0] + xVector * self.edgePosition,
                self.routePoints[self.verticeNumber][1] + yVector * self.edgePosition]


    def print(self):
        for variable, value in vars(self).items():
            print(f"{variable} = {value}")


    def printCoordinates(self):
        coordinates = self.getCoordinates()
        print("device ", self.address, "x: ", coordinates[0], "y: ", coordinates[1])


    def getTrajectory(self, startTime, endTime):
        """
        Zwraca listę odcinków czasowych, w których urządzenie porusza się po linii prostej.
        Stan początkowy do obliczeń bierzemy z obecnego stanu urządzenia (zakładamy, że jest to czas 'startTime').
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

        # Obsługa urządzeń w spoczynku (prędkość 0 lub pozostały czas z powodu błędów zmiennoprzecinkowych)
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

