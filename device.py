import math


#sprawdza, czy packet jest zaadresowany bezposrednio do device - indywidualnie (packet.recipientAddress
#== device.address) albo do jego grupy (packet.recipientAddress == device.groupAddress). Pakiety zaadresowane
#bezposrednio do kogos moga byc obslugiwane wylacznie w etapie 3 (bezposrednie dostarczanie) - kolejne etapy
#(sprayowanie, optymalizacja) nigdy nie powinny ich dotykac, nawet jesli etap 3 nie zdolal ich dostarczyc
#(np. z powodu pamieci albo rejestru odebranych)
def isAddressedDirectlyTo(packet, device):
    if packet.isRecipientGroup:
        return packet.recipientAddress == device.groupAddress
    return packet.recipientAddress == device.address


#liczy udzial adresu (urzadzenia lub grupy) w buforze ostatnio widzianych (lastMetDevices/lastMetGroups) -
#patrz getOneTokenPackets. Mianownikiem jest rozmiar bufora (useBufferOccupancy=False, domyslne, dotychczasowe
#zachowanie) albo jego faktyczna zajetosc, czyli liczba wpisow jeszcze nie-None (useBufferOccupancy=True) -
#np. przy buforze o rozmiarze 250, w ktorym zapisano jak dotad tylko 100 spotkan, mianownikiem jest 100, nie
#250. Gdy zajetosc wynosi 0 (bufor jeszcze zupelnie pusty), zwraca 0.0, by uniknac dzielenia przez zero
def lastMetRatio(buffer, size, address, useBufferOccupancy):
    denominator = size - buffer.count(None) if useBufferOccupancy else size
    if denominator == 0:
        return 0.0
    return buffer.count(address) / denominator


class Device:
    def __init__(self,
                 address,
                 groupAddress,
                 speed,  # in meters per second
                 availableMemory,  # in kilobytes
                 batteryCapacity,  # in microamperehours
                 radioOffPowerConsumption,  # in microamperehours
                 sendingPowerConsumption,  # in microamperehours
                 receivingPowerConsumption,  # in microamperehours
                 radioRange,  # in meters
                 scanInterval,
                 scanDuration,
                 advertisingInterval,
                 routePoints,
                 packets,
                 transferSpeed,
                 verticeNumber=0,
                 edgePosition=0,
                 lastMetDevicesSize=250,
                 lastMetGroupsSize=500,
                 receivedRegisterSize=250,
                 lowPriorityTokensThreshold=2,
                 singleAdvertisingConsumption=0.2,  # w mikroamperogodzinach, koszt jednego (punktowego) rozgloszenia
                 losesEnergy=True,  # czy urzadzenie moze wyczerpac baterie (patrz hasRunOutOfEnergy)
                 ):
        self.address = address
        self.groupAddress = groupAddress
        self.speed = speed
        self.availableMemory = availableMemory
        self.batteryCapacity = batteryCapacity
        self.radioOffPowerConsumption = radioOffPowerConsumption
        self.sendingPowerConsumption = sendingPowerConsumption
        self.receivingPowerConsumption = receivingPowerConsumption
        self.scanInterval = scanInterval
        self.scanDuration = scanDuration
        self.advertisingInterval = advertisingInterval
        self.radioRange = radioRange
        self.routePoints = routePoints
        self.packets = packets
        # wlasne wiadomosci urzadzenia, ktore jeszcze nie stały się dostępne (availableFrom > aktualny czas) -
        # czekaja tutaj, a nie w self.packets, zeby nie liczyc sie do zajetosci pamieci, zanim faktycznie
        # zostana przyjete przez admitScheduledMessages (patrz tam oraz Simulation.admitScheduledMessages
        # i addDevicesFromFile, ktore to pole wypelnia)
        self.scheduledPackets = []
        self.transferSpeed = transferSpeed
        self.verticeNumber = verticeNumber
        self.edgePosition = edgePosition
        self.singleAdvertisingConsumption = singleAdvertisingConsumption
        self.losesEnergy = losesEnergy
        self.busyUntil = -1

        # zuzycie energii skumulowane od t=0 symulacji, w mikroamperogodzinach
        self.consumedPower = 0.0

        # suma bajtow wyslanych/odebranych przez to urzadzenie od t=0 symulacji (patrz
        # Simulation.chargeTransmissionEnergy) - prostsza, mniej "naciagana" alternatywa/dopelnienie
        # metryk energetycznych
        self.bytesSent = 0
        self.bytesReceived = 0

        # ostatni moment (ms), do ktorego koszt bazowy (skanowanie/rozglaszanie/radio wylaczone) zostal
        # doliczony do consumedPower - patrz Simulation._accrueBaselineEnergy
        self.lastEnergyUpdateTime = 0

        # miejsce zajete przez pakiety, ktore beda przeslane w trakcie trwajacej wymiany,
        # a ktorych symulator nie musi fizycznie trzymac w self.packets (patrz consumeMemory/freeMemory)
        self.reservedMemory = 0

        # pakiety z tokensAmount ponizej lub rownym tej wartosci moga zostac usuniete,
        # jesli trzeba zrobic miejsce na nowo przychodzacy pakiet
        self.lowPriorityTokensThreshold = lowPriorityTokensThreshold

        # bufory okrezne z adresami ostatnio napotkanych urzadzen/grup, uzywane do wyznaczania,
        # ktore urzadzenie jest lepszym nosicielem dla pakietow z jednym tokenem (patrz recordMeeting, getOneTokenPackets)
        self.lastMetDevicesSize = lastMetDevicesSize
        self.lastMetGroupsSize = lastMetGroupsSize
        self.lastMetDevices = [None] * lastMetDevicesSize
        self.lastMetGroups = [None] * lastMetGroupsSize
        self.lastMetDevicesWriteIndex = 0
        self.lastMetGroupsWriteIndex = 0

        # bufor okrezny (senderAddress, ID) pakietow, ktore to urzadzenie juz odebralo jako finalny adresat
        # (patrz Simulation.receiveAndAcknowledge) - uzywany do tego, by nie wnioskowac ponownie o pakiet,
        # ktorego dane urzadzenie juz nie posiada, ale ktory juz raz odebrało i skonsumowało. Jak kazdy
        # bufor okrezny, chroni tylko w granicach receivedRegisterSize ostatnio odebranych pakietow -
        # starszy wpis moze zostac nadpisany i wtedy ochrona przed duplikatem dla niego przepada
        self.receivedRegisterSize = receivedRegisterSize
        self.receivedRegister = [None] * receivedRegisterSize
        self.receivedRegisterWriteIndex = 0

        # ID przydzielane nowym pakietom tworzonym przez to urzadzenie w trakcie symulacji (np. nosnikom
        # potwierdzen) - para (self.address, ID) musi pozostac unikalna, wiec addDevicesFromFile ustawia to
        # pole na pierwsza wolna wartosc po wczytaniu wiadomosci z pliku
        self.nextPacketID = 1

    #urzadzenie z losesEnergy=False (domyslnie) ma efektywnie nieograniczona baterie - nigdy nie uznaje
    #sie za wyczerpane, mimo ze consumedPower rosnie normalnie. Dla losesEnergy=True wyczerpanie to
    #consumedPower >= batteryCapacity. Samo wyczerpanie nic jeszcze nie robi - to Simulation
    #(shutDownDevicesWithoutEnergy) decyduje, czy wyczerpane urzadzenie przestaje sie komunikowac
    def hasRunOutOfEnergy(self):
        return self.losesEnergy and self.consumedPower >= self.batteryCapacity

    #moves device to a place it should be after time provided in miliseconds, can hop thorugh multiple waypoints
    def move(self, time):
        reachableDistance = self.speed * time / 1000.0

        while reachableDistance > 0:
            nextVerticeNumber = (self.verticeNumber + 1) % len(self.routePoints)
            p1 = self.routePoints[self.verticeNumber]
            p2 = self.routePoints[nextVerticeNumber]

            edgeLength = math.sqrt(pow((p2[0] - p1[0]), 2) + pow((p2[1] - p1[1]), 2))

            distanceLeftOnEdge = edgeLength * (1.0 - self.edgePosition)

            if reachableDistance >= distanceLeftOnEdge:
                reachableDistance -= distanceLeftOnEdge
                self.verticeNumber = nextVerticeNumber
                self.edgePosition = 0.0
            else:
                self.edgePosition = self.edgePosition + (reachableDistance / edgeLength) if edgeLength > 0 else 0
                reachableDistance = 0


    def getCoordinates(self):
        nextVerticeNumber = (self.verticeNumber + 1) % len(self.routePoints)
        xVector = self.routePoints[nextVerticeNumber][0] - self.routePoints[self.verticeNumber][0]
        yVector = self.routePoints[nextVerticeNumber][1] - self.routePoints[self.verticeNumber][1]
        return [self.routePoints[self.verticeNumber][0] + xVector * self.edgePosition,
                self.routePoints[self.verticeNumber][1] + yVector * self.edgePosition]


    #to samo, co move(time) + getCoordinates(), ale NIE zmienia stanu urzadzenia (nie dotyka
    #verticeNumber/edgePosition) - liczy tylko, gdzie urzadzenie BYLOBY po danym czasie. Uzywane tam,
    #gdzie trzeba "podpytac" o wiele hipotetycznych pozycji w czasie bez faktycznego przesuwania
    #urzadzenia (patrz Simulation.getSortedContactMoments)
    def getCoordinatesAfterTime(self, elapsedTime):
        reachableDistance = self.speed * elapsedTime / 1000.0
        verticeNumber = self.verticeNumber
        edgePosition = self.edgePosition

        while reachableDistance > 0:
            nextVerticeNumber = (verticeNumber + 1) % len(self.routePoints)
            p1 = self.routePoints[verticeNumber]
            p2 = self.routePoints[nextVerticeNumber]

            edgeLength = math.sqrt(pow((p2[0] - p1[0]), 2) + pow((p2[1] - p1[1]), 2))

            distanceLeftOnEdge = edgeLength * (1.0 - edgePosition)

            if reachableDistance >= distanceLeftOnEdge:
                reachableDistance -= distanceLeftOnEdge
                verticeNumber = nextVerticeNumber
                edgePosition = 0.0
            else:
                edgePosition = edgePosition + (reachableDistance / edgeLength) if edgeLength > 0 else 0
                reachableDistance = 0

        nextVerticeNumber = (verticeNumber + 1) % len(self.routePoints)
        xVector = self.routePoints[nextVerticeNumber][0] - self.routePoints[verticeNumber][0]
        yVector = self.routePoints[nextVerticeNumber][1] - self.routePoints[verticeNumber][1]
        return [self.routePoints[verticeNumber][0] + xVector * edgePosition,
                self.routePoints[verticeNumber][1] + yVector * edgePosition]


    def print(self):
        for variable, value in vars(self).items():
            print(f"{variable} = {value}")


    def printCoordinates(self):
        coordinates = self.getCoordinates()
        print("device ", self.address, "x: ", coordinates[0], "y: ", coordinates[1])


    def sortPacketsByAvailabilityTime(self):
        self.packets.sort(key=lambda packet: packet.availableFrom)


    #zwraca pierwszy moment >= timeStart, w ktorym urzadzenie wysyla advertisement
    #zaklada, ze wszystkie urzadzenia licza advertisementy od globalnego czasu 0
    def getFirstAdvertisementTimeAfter(self, timeStart):
        return math.ceil(timeStart / self.advertisingInterval) * self.advertisingInterval


    #sprawdza, czy w danym momencie urzadzenie ma wlaczone skanowanie
    def isTimeInScanningWindows(self, time):
        positionInCycle = time % self.scanInterval
        return positionInCycle < self.scanDuration


    #zwraca wlasne pakiety zaadresowane bezposrednio do recipientAddress, ktore sa juz dostepne
    #(availableFrom <= currentTime), posortowane malejaco po liczbie tokenow
    def getPacketsAddressedTo(self, recipientAddress, currentTime):
        packets = [packet for packet in self.packets
                   if not packet.isRecipientGroup
                   and packet.recipientAddress == recipientAddress
                   and packet.availableFrom <= currentTime]
        packets.sort(key=lambda packet: packet.tokensAmount, reverse=True)
        return packets


    #jak getPacketsAddressedTo, ale dla pakietow grupowych zaadresowanych do groupAddress - sortowane
    #rosnaco (a nie malejaco) po liczbie tokenow, bo etap 3b oferuje pakiety grupowe od najmniejszej
    #liczby tokenow (patrz exchangeMessages); dzieki temu, jesli oferta zostanie obcieta do MTU
    #(capRecordsToMtu), to wlasnie te pakiety przetrwaja obciecie
    def getPacketsAddressedToGroup(self, groupAddress, currentTime):
        packets = [packet for packet in self.packets
                   if packet.isRecipientGroup
                   and packet.recipientAddress == groupAddress
                   and packet.availableFrom <= currentTime]
        packets.sort(key=lambda packet: packet.tokensAmount)
        return packets


    #ile bajtow wolnej pamieci ma urzadzenie: pojemnosc pomniejszona o pakiety faktycznie przechowywane
    #oraz o pamiec zarezerwowana (jeszcze) nie na fizyczne pakiety, a na trwajaca wymiane (patrz consumeMemory/freeMemory)
    def getAvailableMemory(self, currentTime):
        usedByPackets = 0

        #pakiety, które będą dostępne dopiero w przyszłości także mogą się znaleźć w packets, dlatego trzeba je odfiltrować
        for packet in self.packets:
            if packet.availableFrom <= currentTime:
                usedByPackets += packet.getTransmissionLength()
        return self.availableMemory - usedByPackets - self.reservedMemory


    def consumeMemory(self, amount):
        self.reservedMemory += amount


    def freeMemory(self, amount):
        self.reservedMemory -= amount


    #probuje dodac pakiet do pamieci urzadzenia. Jesli nie miesci sie od razu, probuje zwolnic miejsce
    #usuwajac pakiety o niskim priorytecie (tokensAmount <= lowPriorityTokensThreshold). Pakiety adresowane
    #do urzadzenia protectedAddress lub do jego grupy protectedGroupAddress (czyli do urzadzenia, z ktorym
    #wlasnie trwa komunikacja) nie sa usuwane w ten sposob, bo moga byc jeszcze potrzebne do przekazania
    #wlasnie temu urzadzeniu w tej samej turze. Jesli mimo to nie ma miejsca, pakiet przepada. Pakiet staje
    #sie dostepny (do dalszego przesylania) od currentTime.
    #checkFeasibilityBeforeRemoving (patrz Simulation.checkEvictionFeasibilityBeforeRemoving) decyduje o
    #strategii usuwania: True - najpierw sprawdzamy, czy usuniecie wszystkich dozwolonych pakietow w ogole
    #wystarczy, i usuwamy tylko wtedy (inaczej pakiet i tak by przepadl, a usuwanie bylo by bezcelowa strata
    #danych); False - usuwamy "na slepo", po jednym, dopoki nie zrobi sie miejsca albo nie zabraknie kandydatow,
    #nawet jesli finalnie i tak nie wystarczy.
    #Zwraca (czyDodano, eksmitowanePakiety) - eksmitowanePakiety to lista (indeks, pakiet) par, gdzie
    #indeks to pozycja pakietu w self.packets W MOMENCIE jego usuniecia (patrz nizej, czemu to wazne).
    #Pozwala wywolujacemu precyzyjnie wycofac skutki tego wywolania (patrz
    #transmitDirectPackets/transmitDirectGroupPackets), bez kopiowania calej self.packets
    def addPacketIfMemoryAvailable(self, packet, currentTime, isRemovingAllowed, checkFeasibilityBeforeRemoving=True,
                                    protectedAddress=None, protectedGroupAddress=None):
        packetLength = packet.getTransmissionLength()
        evictedPackets = []

        if packetLength > self.getAvailableMemory(currentTime) and isRemovingAllowed:
            removablePackets = sorted(
                (p for p in self.packets
                 if p.tokensAmount < self.lowPriorityTokensThreshold
                 and not (p.isRecipientGroup and p.recipientAddress == protectedGroupAddress)
                 and not (not p.isRecipientGroup and p.recipientAddress == protectedAddress)),
                key=lambda p: p.tokensAmount
            )
            if checkFeasibilityBeforeRemoving:
                freeableMemory = sum(p.getTransmissionLength() for p in removablePackets)
                shouldAttemptRemoval = packetLength <= self.getAvailableMemory(currentTime) + freeableMemory
            else:
                shouldAttemptRemoval = True

            if shouldAttemptRemoval:
                for removablePacket in removablePackets:
                    if packetLength <= self.getAvailableMemory(currentTime):
                        break
                    # indeks PRZED usunieciem - potrzebny, by przy wycofaniu wstawic pakiet z powrotem
                    # na dokladnie to samo miejsce w liscie, a nie np. na jej koniec. W wielu miejscach
                    # kodu (getPacketsAddressedTo, getOneTokenPackets...) sortowanie po tokensAmount jest
                    # stabilne - przy remisie decyduje wzgledna kolejnosc w self.packets, wiec jakakolwiek
                    # zmiana tej kolejnosci (nawet bez zmiany ZBIORU pakietow) zmienia wynik symulacji
                    removedIndex = self.packets.index(removablePacket)
                    self.removePacket(removablePacket)
                    evictedPackets.append((removedIndex, removablePacket))

        if packetLength > self.getAvailableMemory(currentTime):
            return False, evictedPackets  # nawet po probie zwolnienia miejsca pakiet sie nie miesci - zostaje utracony

        packet.availableFrom = currentTime
        self.packets.append(packet)
        return True, evictedPackets


    #przenosi z self.scheduledPackets do self.packets te wlasne wiadomosci urzadzenia, ktore wlasnie staly
    #sie dostepne (availableFrom <= currentTime), przepuszczajac kazda przez addPacketIfMemoryAvailable -
    #dokladnie ten sam mechanizm przyjmowania/eksmisji, co dla pakietow otrzymywanych od innych urzadzen.
    #Jesli nie ma miejsca nawet po probie eksmisji, wiadomosc przepada tak jak kazdy inny pakiet bez miejsca.
    #protectedAddress/protectedGroupAddress - jak w addPacketIfMemoryAvailable: gdy wywolywane w trakcie
    #trwajacego kontaktu (patrz exchangeMessages), powinny chronic pakiety adresowane do aktualnego partnera
    #tego kontaktu, zeby eksmisja nie zgubila czegos, co i tak za chwile zostanie mu poprawnie dostarczone
    def admitScheduledMessages(self, currentTime, checkFeasibilityBeforeRemoving,
                                protectedAddress=None, protectedGroupAddress=None):
        dueMessages = [packet for packet in self.scheduledPackets if packet.availableFrom <= currentTime]
        self.scheduledPackets = [packet for packet in self.scheduledPackets if packet.availableFrom > currentTime]

        for packet in dueMessages:
            self.addPacketIfMemoryAvailable(packet, currentTime, True, checkFeasibilityBeforeRemoving,
                                             protectedAddress, protectedGroupAddress)


    def removePacket(self, packet):
        self.packets.remove(packet)


    #przydziela kolejne, dotad nieuzyte ID dla nowego pakietu tworzonego przez to urzadzenie w trakcie symulacji
    def allocatePacketID(self):
        ID = self.nextPacketID
        self.nextPacketID += 1
        return ID


    #para (senderAddress, ID) jednoznacznie identyfikuje pakiet - sluzy do sprawdzenia,
    #czy urzadzenie juz go posiada (np. zeby nie oferowac mu ponownie tego samego pakietu)
    def hasPacket(self, senderAddress, ID):
        return any(packet.senderAddress == senderAddress and packet.ID == ID for packet in self.packets)


    #liczy wlasne pakiety, ktore kwalifikuja sie do zaanonsowania pakietem informujacym, czyli juz
    #dostepne (availableFrom <= currentTime), spelniajace tokensPredicate i z pominieciem tych
    #zaadresowanych bezposrednio do self albo do otherDevice (patrz isAddressedDirectlyTo) - takie
    #pakiety obsluguje wylacznie etap 3
    def _countAnnounceablePackets(self, currentTime, otherDevice, tokensPredicate):
        count = 0
        for packet in self.packets:
            if packet.availableFrom > currentTime:
                continue
            if isAddressedDirectlyTo(packet, self) or isAddressedDirectlyTo(packet, otherDevice):
                continue
            if not tokensPredicate(packet.tokensAmount):
                continue
            count += 1
        return count


    #liczba wlasnych pakietow z tokensAmount > 1, ktore warto dalej rozglaszac innym urzadzeniom w fazie
    #sprayowania (patrz prepareRequestForAnotherDevice, ktore oferuje wylacznie takie pakiety)
    def getInfoPacketLength(self, currentTime, otherDevice):
        return self._countAnnounceablePackets(currentTime, otherDevice, lambda tokens: tokens > 1)


    #jak getInfoPacketLength, ale dla pakietow z tokensAmount == 1 - uzywane do osobnego pakietu
    #informujacego w fazie optymalizacji (patrz getOneTokenPackets)
    def getOneTokenInfoPacketLength(self, currentTime, otherDevice):
        return self._countAnnounceablePackets(currentTime, otherDevice, lambda tokens: tokens == 1)


    #wybiera z wlasnych pakietow te, ktore zostana zaoferowane otherDevice w fazie sprayowania:
    #zaczynajac od pakietu z najwieksza liczba tokenow, dopoki miesza sie w podanym limicie pamieci (availableMemory
    #otherDevice). Pakiety zaadresowane bezposrednio do self albo do otherDevice (patrz isAddressedDirectlyTo -
    #takie pakiety obsluguje wylacznie etap 3), pakiety ktore otherDevice juz posiada (para senderAddress+ID)
    #oraz pakiety z jednym tokenem (obslugiwane osobno, patrz getOneTokenPackets) sa pomijane
    def prepareRequestForAnotherDevice(self, availableMemory, currentTime, otherDevice):
        candidates = [packet for packet in self.packets
                      if packet.availableFrom <= currentTime
                      and packet.tokensAmount > 1
                      and not isAddressedDirectlyTo(packet, self)
                      and not isAddressedDirectlyTo(packet, otherDevice)
                      and not otherDevice.hasPacket(packet.senderAddress, packet.ID)]
        candidates.sort(key=lambda packet: packet.tokensAmount, reverse=True)

        selectedPackets = []
        usedMemory = 0
        for packet in candidates:
            packetLength = packet.getTransmissionLength()
            if usedMemory + packetLength <= availableMemory:
                selectedPackets.append(packet)
                usedMemory += packetLength

        return selectedPackets


    #uzywane w (nowym) etapie 3 (bezposrednie dostarczanie oparte na ofercie/zadaniu): analizuje oferte
    #otherDevice (liste jego pakietow zaadresowanych do self) i wybiera z niej te, o ktore self zazada.
    #Pomija pakiety, ktore self juz posiada, oraz te, dla ktorych self ma wpis w rejestrze odebranych
    #(hasReceived) - taki pakiet zostal juz kiedys odebrany i skonsumowany, nie ma sensu prosic o niego
    #ponownie. Z pozostalych wybiera zachlannie - domyslnie od najwiekszej liczby tokenow, a gdy
    #prioritizeFewestTokens=True, od najmniejszej - dopoki miesci sie w podanym limicie pamieci
    def selectPacketsToRequest(self, offeredPackets, availableMemory, prioritizeFewestTokens=False):
        candidates = [packet for packet in offeredPackets
                      if not self.hasPacket(packet.senderAddress, packet.ID)
                      and not self.hasReceived(packet.senderAddress, packet.ID)]
        candidates.sort(key=lambda packet: packet.tokensAmount, reverse=not prioritizeFewestTokens)

        selectedPackets = []
        usedMemory = 0
        for packet in candidates:
            packetLength = packet.getTransmissionLength()
            if usedMemory + packetLength <= availableMemory:
                selectedPackets.append(packet)
                usedMemory += packetLength

        return selectedPackets


    #odnotowuje spotkanie z otherDevice w buforach okreznych lastMetDevices/lastMetGroups,
    #nadpisujac najstarszy wpis, gdy bufor jest juz pelny
    def recordMeeting(self, otherDevice):
        self.lastMetDevices[self.lastMetDevicesWriteIndex] = otherDevice.address
        self.lastMetDevicesWriteIndex = (self.lastMetDevicesWriteIndex + 1) % self.lastMetDevicesSize

        self.lastMetGroups[self.lastMetGroupsWriteIndex] = otherDevice.groupAddress
        self.lastMetGroupsWriteIndex = (self.lastMetGroupsWriteIndex + 1) % self.lastMetGroupsSize


    #odnotowuje w rejestrze odebranych, ze to urzadzenie odebralo pakiet (senderAddress, ID) jako jego
    #finalny adresat, nadpisujac najstarszy wpis, gdy bufor jest juz pelny
    def recordReceived(self, senderAddress, ID):
        self.receivedRegister[self.receivedRegisterWriteIndex] = (senderAddress, ID)
        self.receivedRegisterWriteIndex = (self.receivedRegisterWriteIndex + 1) % self.receivedRegisterSize


    #sprawdza, czy para (senderAddress, ID) jest w rejestrze odebranych, czyli czy to urzadzenie juz
    #kiedys odebralo ten pakiet jako jego finalny adresat (nawet jesli juz go fizycznie nie posiada)
    def hasReceived(self, senderAddress, ID):
        return (senderAddress, ID) in self.receivedRegister


    #wybiera wlasne pakiety z jednym tokenem (nie da sie ich juz podzielic przez sprayowanie), dla ktorych
    #otherDevice spotykalo ich odbiorce (adres lub grupe) czesciej niz my - taki pakiet oddajemy mu,
    #bo ma wieksza szanse dostarczyc go dalej. Najpierw pakiety wygrane dzieki lastMetDevices, potem te
    #wygrane dzieki lastMetGroups. Pakiety, ktore otherDevice juz posiada (para senderAddress+ID), oraz
    #pakiety zaadresowane bezposrednio do self albo do otherDevice (patrz isAddressedDirectlyTo - takie
    #pakiety obsluguje wylacznie etap 3) sa pomijane
    def getOneTokenPackets(self, currentTime, otherDevice, useBufferOccupancy=False):
        deviceBasedPackets = []
        groupBasedPackets = []

        for packet in self.packets:
            if packet.tokensAmount != 1 or packet.availableFrom > currentTime:
                continue

            if otherDevice.hasPacket(packet.senderAddress, packet.ID):
                continue

            if isAddressedDirectlyTo(packet, self) or isAddressedDirectlyTo(packet, otherDevice):
                continue

            if packet.isRecipientGroup:
                ownRatio = lastMetRatio(self.lastMetGroups, self.lastMetGroupsSize, packet.recipientAddress, useBufferOccupancy)
                otherRatio = lastMetRatio(otherDevice.lastMetGroups, otherDevice.lastMetGroupsSize, packet.recipientAddress, useBufferOccupancy)
                if otherRatio > ownRatio:
                    groupBasedPackets.append(packet)
            else:
                ownRatio = lastMetRatio(self.lastMetDevices, self.lastMetDevicesSize, packet.recipientAddress, useBufferOccupancy)
                otherRatio = lastMetRatio(otherDevice.lastMetDevices, otherDevice.lastMetDevicesSize, packet.recipientAddress, useBufferOccupancy)
                if otherRatio > ownRatio:
                    deviceBasedPackets.append(packet)

        return deviceBasedPackets + groupBasedPackets