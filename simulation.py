class Simulation:

    def __init__(self):
        #each device is stored under its address, name also can be a good option
        self.devices = {}
    #moves all devices to locations which they reach after time slice
    def moveAll(self, time):
        for device in self.devices.values():
            device.move(time)