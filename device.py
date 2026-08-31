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
        reachableDistance = self.speed*time/1000
        nextVerticeNumber = (self.verticeNumber + 1) % len(self.routePoints)
        while(reachableDistance > 0):
            edgeLength = math.sqrt(pow((self.routePoints[nextVerticeNumber][0] - self.routePoints[self.verticeNumber][0]), 2) +
                                   pow((self.routePoints[nextVerticeNumber][1] - self.routePoints[self.verticeNumber][1]), 2))
            if(reachableDistance > edgeLength):
                reachableDistance -= edgeLength
                self.verticeNumber = nextVerticeNumber
            else:
                self.edgePosition = self.edgePosition + reachableDistance / edgeLength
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