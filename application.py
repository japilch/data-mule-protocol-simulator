#application.py
from simulation import Simulation
from metrics import printEnergyConsumption, printMetricsCsvHeader, printMetricsCsvRow, printFinalIndividualDeliveryTime

simulation = Simulation(lowPriorityTokensThreshold=4)
simulation.addDevicesFromFile("data/devices/devices_generated.json", "data/messages/messages_generated.json")

stepDuration = 60000  # w milisekundach
stepsCount = 1440
packetsReceivedPerStep = 5  # ile pakietow kazde urzadzenie odbiera (i potwierdza) w jednym kroku
metricsEveryStep = 10  # co ile krokow wypisywac metryki

printMetricsCsvHeader(simulation)

currentTime = 0
for step in range(1, stepsCount):
    simulation.admitScheduledMessages(currentTime)
    simulation.exchangeMessages(currentTime, stepDuration)
    currentTime += stepDuration
    simulation.receiveAndAcknowledge(currentTime, packetsReceivedPerStep)
    simulation.updateEnergyMetrics(currentTime)
    simulation.moveAll(stepDuration)

    if step % metricsEveryStep == 0:
#        printEnergyConsumption(simulation, currentTime)
        printMetricsCsvRow(simulation, currentTime)

printFinalIndividualDeliveryTime(simulation)

#simulation.printDevices()