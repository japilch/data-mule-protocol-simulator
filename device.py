class Device:
    def __init__(self,
                 routePoints,
                 speed, #in meters per second
                 edgeNumber=0,
                 edgePosition=0
                 ):
        self.routePoints = routePoints
        self.speed = speed
        self.edgeNumber = edgeNumber
        self.edgePosition = edgePosition

    #time in seconds
    def move(self, time):
        nextEdgeNumber = (self.edgeNumber + 1) % len(self.routePoints)
        while(time > 0):
            distance =
