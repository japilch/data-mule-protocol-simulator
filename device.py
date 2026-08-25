import math

class Device:
    def __init__(self,
                 routePoints,
                 speed, #in meters per second
                 verticeNumber=0,
                 edgePosition=0
                 ):
        self.routePoints = routePoints
        self.speed = speed
        self.verticeNumber = verticeNumber
        self.edgePosition = edgePosition

        #constructor initializing using json should be added

    #moves device to a place it should be after time provided in miliseconds, can hop thorugh multiple waypoints
    def move(self, time):
        reachableDistance = self.speed*time/1000
        nextVerticeNumber = (self.verticeNumber + 1) % len(self.routePoints)
        while(reachableDistance > 0):
            edgeLength = math.sqrt(pow((self.routePoints[nextVerticeNumber][0] - self.routePoints[nextVerticeNumber][0]), 2) +
                                   pow((self.routePoints[nextVerticeNumber][1] - self.routePoints[nextVerticeNumber][1]), 2))
            if(reachableDistance > edgeLength):
                reachableDistance -= edgeLength
                self.verticeNumber = nextVerticeNumber
            else:
                self.edgePosition = reachableDistance / edgeLength
                reachableDistance = 0

    def getCoordinates(self):
        nextVerticeNumber = (self.verticeNumber + 1) % len(self.routePoints)
        xVector = self.routePoints[nextVerticeNumber][0] - self.routePoints[self.verticeNumber][0]
        yVector = self.routePoints[nextVerticeNumber][1] - self.routePoints[self.verticeNumber][1]
        return [self.routePoints[self.verticeNumber][0] + xVector * self.edgePosition,
                self.routePoints[self.verticeNumber][1] + yVector * self.edgePosition]