#metrics.py


def printEnergyConsumption(simulation, currentTime):
    print(f"--- zuzycie energii (t={currentTime} ms) ---")
    for address, consumedPower in simulation.getPowerConsumption().items():
        print(f"  urzadzenie {address}: {consumedPower:.4f} uAh")


def printIndividualDeliveryMetrics(simulation, currentTime):
    print(f"--- metryki dostarczania indywidualnego (t={currentTime/1000} s) ---")
    print(f"  wspolczynnik dostarczenia: {simulation.getIndividualDeliveryRatio(currentTime):.4f}")
    print(f"  wspolczynnik potwierdzonego dostarczenia: {simulation.getIndividualConfirmedDeliveryRatio(currentTime):.4f}")
    print(f"  sredni czas w sieci: {simulation.getAverageIndividualTimeInNetwork(currentTime)/1000:.2f} s")


def printMemoryMetrics(simulation, currentTime):
    print(f"--- metryki pamieci (t={currentTime/1000} s) ---")
    print(f"  srednia zajetosc pamieci: {simulation.getAverageMemoryUsage(currentTime):.2%}")
    print(f"  wariancja zajetosci pamieci: {simulation.getMemoryUsageVariance(currentTime):.6f}")
    print(f"  odsetek urzadzen zajetych w ponad 90%: {simulation.getHighMemoryUsageDeviceRatio(currentTime):.2%}")


#tylko dla wiadomosci indywidualnych, ktore zostaly juz dostarczone - w przeciwienstwie do
#getAverageIndividualTimeInNetwork (ktora liczy sie na biezaco), ta metryka ma sens tylko RAZ, na koniec
#symulacji (patrz getAverageIndividualDeliveryTime), kiedy wiekszosc wiadomosci juz zdazyla dotrzec
def printFinalIndividualDeliveryTime(simulation):
    print(f"sredni czas dostarczenia wiadomosci indywidualnych: {simulation.getAverageIndividualDeliveryTime()/1000:.2f} s")


#naglowek wiersza CSV wypisywanego przez printMetricsCsvRow - do wypisania raz, przed pierwszym wierszem
def printMetricsCsvHeader():
    print("czas [min];wspolczynnik dostarczenia indywidualnego;wspolczynnik potwierdzonego dostarczenia indywidualnego;"
          "sredni czas w sieci indywidualny;wariancja czasu w sieci indywidualnego;srednia zajetosc pamieci;"
          "wariancja zajetosci pamieci;odsetek urzadzen zajetych w ponad 90%;wspolczynnik dostarczenia grupowego;"
          "sredni zasieg grupowy;wariancja zasiegu grupowego;srednie zuzycie energii na komunikacje;"
          "wariancja zuzycia energii na komunikacje")


#jeden wiersz CSV (separator ';', zgodnie z printMetricsCsvHeader) ze wszystkimi metrykami dostarczania
#i pamieci na dany moment - do wygodnego importu do Excela
def printMetricsCsvRow(simulation, currentTime):
    print(f"{currentTime/60000:g};"
          f"{simulation.getIndividualDeliveryRatio(currentTime):.4f};"
          f"{simulation.getIndividualConfirmedDeliveryRatio(currentTime):.4f};"
          f"{simulation.getAverageIndividualTimeInNetwork(currentTime)/1000:.2f};"
          f"{simulation.getIndividualTimeInNetworkVariance(currentTime)/1_000_000:.2f};"
          f"{simulation.getAverageMemoryUsage(currentTime):.2%};"
          f"{simulation.getMemoryUsageVariance(currentTime):.6f};"
          f"{simulation.getHighMemoryUsageDeviceRatio(currentTime):.2%};"
          f"{simulation.getGroupDeliveryRatio(currentTime):.4f};"
          f"{simulation.getAverageGroupReachRatio(currentTime):.2%};"
          f"{simulation.getGroupReachRatioVariance(currentTime):.6f};"
          f"{simulation.getAverageCommunicationEnergyCost(currentTime):.4f};"
          f"{simulation.getCommunicationEnergyCostVariance(currentTime):.6f}")
