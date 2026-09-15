#application.py
from simulation import Simulation

simulation = Simulation()
simulation.addDevicesFromFile("data/devices/devices2.json", "data/messages/messages2.json")

stepDuration = 1000  # w milisekundach
stepsCount = 20

currentTime = 0
for step in range(stepsCount):
    simulation.exchangeMessages(currentTime, stepDuration)
    simulation.moveAll(stepDuration)
    currentTime += stepDuration

simulation.printDevices()