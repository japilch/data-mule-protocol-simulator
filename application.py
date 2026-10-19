#application.py
from simulation import Simulation
from metrics import printEnergyConsumption, printDeliveryMetrics

simulation = Simulation()
simulation.addDevicesFromFile("data/devices/devices_generated.json", "data/messages/messages_generated.json")

stepDuration = 1000  # w milisekundach
stepsCount = 200
packetsReceivedPerStep = 5  # ile pakietow kazde urzadzenie odbiera (i potwierdza) w jednym kroku
metricsEveryStep = 5  # co ile krokow wypisywac metryki

currentTime = 0
for step in range(stepsCount):
    simulation.exchangeMessages(currentTime, stepDuration)
    currentTime += stepDuration
    simulation.receiveAndAcknowledge(currentTime, packetsReceivedPerStep)
    simulation.updateEnergyMetrics(stepDuration)
    simulation.moveAll(stepDuration)

    if step % metricsEveryStep == 0:
        printEnergyConsumption(simulation, currentTime)
        printDeliveryMetrics(simulation, currentTime)

#simulation.printDevices()