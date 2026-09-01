#application.py
from simulation import Simulation

simulation = Simulation()
simulation.addDevicesFromFile("data/devices/devices.json", "data/messages/messages.json")

simulation.moveAll(1000)
simulation.printDevicesCoordinates()
simulation.moveAll(1000)
simulation.printDevicesCoordinates()