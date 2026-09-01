#simulation.py
import heapq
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
                advertisingDuration = deviceData['advertisingDuration'],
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