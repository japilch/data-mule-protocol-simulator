import json
from device import Device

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


    def addDevicesFromFile(self, devicesFilePath):
        try:
            with open(devicesFilePath, 'r', encoding='utf-8') as f:
                devicesJson = json.load(f)
        except FileNotFoundError:
            print(f"Error: File '{devicesFilePath}' not found.")
            raise
        except json.JSONDecodeError as e:
            print(f"Error: Invalid JSON format in file '{devicesFilePath}'.")
            print(f"Details: {e}")
            raise

        for deviceData in devicesJson:
            routeFilePath = deviceData['routeFilePath']
            try:
                with open(routeFilePath, 'r', encoding='utf-8') as f:
                    routeJson = json.load(f)
            except FileNotFoundError:
                print(f"Error: File '{routeFilePath}' not found.")
                raise
            except json.JSONDecodeError as e:
                print(f"Error: Invalid JSON format in file '{routeFilePath}'.")
                print(f"Details: {e}")
                raise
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
                routePoints = routeJson['route'],
                verticeNumber=0,
                edgePosition=0
            )

            self.devices[device.address] = device


    #moves all devices to locations which they reach after time slice
    def moveAll(self, time):
        for device in self.devices.values():
            device.move(time)