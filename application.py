#application.py
from simulation import Simulation

simulation = Simulation()
simulation.addDevicesFromFile("data/devices/devices2.json", "data/messages/messages2.json")

print(simulation.findFirstContactInterval(simulation.getDeviceById(1), simulation.getDeviceById(2), 0, 100000))

# simulation.moveAll(1000)
# simulation.printDevicesCoordinates()
# simulation.moveAll(1000)
# simulation.printDevicesCoordinates()