from simulation import Simulation

simulation = Simulation()
simulation.addDevicesFromFile("data/devices/devices.json")

simulation.moveAll(1000)
simulation.printDevicesCoordinates()
simulation.moveAll(1000)
simulation.printDevicesCoordinates()