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