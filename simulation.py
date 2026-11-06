#simulation.py
import copy
import math
from itertools import chain

from device import Device
from jsonUtils import readJsonFromFile
from packet import Packet


class Simulation:

    def __init__(self,
                 checkEvictionFeasibilityBeforeRemoving=True,
                 lowPriorityTokensThreshold=2,
                 initialMessageTokens=16,
                 packetLengthLimit=4096,
                 lastMetDevicesSize=250,
                 lastMetGroupsSize=500,
                 receivedRegisterSize=250,
                 shutDownDevicesWithoutEnergy=False,
                 enableOptimizationPhase=True,
                 useBufferOccupancyInOneTokenRatio=False):
        #each device is stored under its address, name also can be a good option
        self.devices = {}
        # these variables are meant to be stored in config file in te future
        self.initialMessageTokens = initialMessageTokens

        #strategia usuwania pakietow o niskim priorytecie w Device.addPacketIfMemoryAvailable, gdy nowy
        #pakiet nie miesci sie od razu. True (domyslnie) - najpierw sprawdz, czy usuniecie wszystkich
        #dozwolonych pakietow w ogole wystarczy, i usuwaj tylko wtedy (unika bezcelowej straty danych,
        #gdy przychodzacy pakiet i tak by nie zmiescil). False - usuwaj "na slepo", bez tego sprawdzenia
        self.checkEvictionFeasibilityBeforeRemoving = checkEvictionFeasibilityBeforeRemoving

        #czy urzadzenie, ktoremu zabraknie energii (Device.hasRunOutOfEnergy - wymaga losesEnergy=True
        #na tym urzadzeniu), ma sie "wylaczyc": przestac podejmowac jakakolwiek komunikacje (patrz
        #exchangeMessages, updateEnergyMetrics), choc wciaz sie przemieszcza (patrz moveAll - w ogole tego
        #nie dotyka, bo zakladamy, ze urzadzenia jezdza na pojazdach). Domyslnie False - bateria nie jest
        #w ogole brana pod uwage, zachowanie identyczne jak przed wprowadzeniem tej flagi
        self.shutDownDevicesWithoutEnergy = shutDownDevicesWithoutEnergy

        #czy w exchangeMessages wykonywana jest faza optymalizacji (wymiana tablic lastMetDevices/lastMetGroups
        #i pakietow jednotokenowych - patrz recordMeeting/getOneTokenPackets). Domyslnie True - zachowanie
        #identyczne jak przed wprowadzeniem tej flagi. False calkowicie ja pomija: oba urzadzenia przechodza
        #prosto do zwolnienia pamieci fazy sprayowania, bez zadnej dodatkowej transmisji/kosztu energetycznego
        self.enableOptimizationPhase = enableOptimizationPhase

        #mianownik stosunku uzywanego w Device.getOneTokenPackets (patrz lastMetRatio w device.py) przy
        #porownywaniu, kto czesciej widzial odbiorce pakietu jednotokenowego. Domyslnie False - mianownikiem
        #jest zawsze pelny rozmiar bufora (lastMetDevicesSize/lastMetGroupsSize), tak jak przed wprowadzeniem
        #tej flagi. True - mianownikiem jest faktyczna zajetosc bufora (liczba wpisow jeszcze nie-None), np.
        #przy buforze o rozmiarze 250, w ktorym zapisano jak dotad tylko 100 spotkan, dzieli przez 100, nie 250
        self.useBufferOccupancyInOneTokenRatio = useBufferOccupancyInOneTokenRatio

        #MTU - maksymalny rozmiar kazdego pakietu wysylanego w eterze, w tym pakietow informacyjnych
        #(oferta/zadanie/info) - patrz capRecordsToMtu/capRecordCountToMtu. Dla pakietu z wiadomoscia
        #ogranicza, do jakiego rozmiaru moze urosnac doklejajac potwierdzenia (patrz acknowledgePacket)
        self.packetLengthLimit = packetLengthLimit

        # parametry przekazywane kazdemu urzadzeniu tworzonemu w addDevicesFromFile - patrz Device.__init__
        # (lowPriorityTokensThreshold, lastMetDevicesSize, lastMetGroupsSize, receivedRegisterSize)
        self.lowPriorityTokensThreshold = lowPriorityTokensThreshold
        self.lastMetDevicesSize = lastMetDevicesSize
        self.lastMetGroupsSize = lastMetGroupsSize
        self.receivedRegisterSize = receivedRegisterSize

        # dane do metryk dostarczania - dotycza tylko wiadomosci indywidualnych (nie grupowych)
        self._messageAvailableFrom = {}  # {(senderAddress, ID): availableFrom} dla kazdej wiadomosci wczytanej z pliku
        self._deliveredAt = {}  # {(senderAddress, ID): currentTime pierwszego dostarczenia do adresata}
        self._acknowledgedAt = {}  # {(senderAddress, ID): currentTime pierwszego dotarcia potwierdzenia do nadawcy}

        # dane do metryk dostarczania wiadomosci grupowych (patrz cleanupAfterCommunication,
        # getGroupDeliveryRatio, getAverageGroupReachRatio)
        self._groupMessageAvailableFrom = {}  # {(senderAddress, ID): availableFrom} dla kazdej wiadomosci grupowej
        self._groupMessageTargetGroup = {}  # {(senderAddress, ID): groupAddress}, do ktorej wiadomosc jest adresowana
        self._groupMessageReceivedBy = {}  # {(senderAddress, ID): set adresow czlonkow grupy, ktorzy ja juz odebrali}
        self._groupMessageDeliveredToAllAt = {}  # {(senderAddress, ID): currentTime pierwszego dostarczenia do CALEJ grupy}
        self._groupMemberCountCache = {}  # {groupAddress: liczba urzadzen z tym groupAddress} - self.devices sie nie zmienia


    def printDevices(self):
        for ID, device in self.devices.items():
            print("Device with address: ", ID)
            device.print()
            print("\n")


    def printDevicesCoordinates(self):
        for ID, device in self.devices.items():
            device.printCoordinates()


    def addDevicesFromFile(self, devicesFilePath, messagesFilePath):
        devicesJson = readJsonFromFile(devicesFilePath)
        messages = readJsonFromFile(messagesFilePath)

        groupedMessages = {}

        for message in messages:
            sender = message["senderAddress"]

            if sender not in groupedMessages:
                groupedMessages[sender] = []

            packet = Packet(
                senderAddress = message['senderAddress'],
                recipientAddress = message['recipientAddress'],
                isRecipientGroup = message['isRecipientGroup'],
                availableFrom = message['availableFrom'],
                tokensAmount = self.initialMessageTokens,
                ID = None,  # nadpisywane nizej, po posortowaniu pakietow urzadzenia po availableFrom
                acknowledgements = message.get('acknowledgements', []),  # swiezo wczytana wiadomosc nie ma jeszcze potwierdzen
                length = message['length']
            )

            groupedMessages[sender].append(packet)


        for deviceData in devicesJson:
            routeFilePath = deviceData['routeFilePath']
            routeJson = readJsonFromFile(routeFilePath)

            if deviceData['address'] not in groupedMessages:
                groupedMessages[deviceData['address']] = []

            ownMessages = groupedMessages[deviceData['address']]
            ownMessages.sort(key=lambda packet: packet.availableFrom)

            device = Device(
                address = deviceData['address'],
                groupAddress = deviceData['groupAddress'],
                speed = deviceData['speed'],
                # plik podaje availableMemory w kilobajtach (patrz Device.__init__), a caly rachunek pamieci
                # w symulatorze (Packet.getTransmissionLength, Device.getAvailableMemory) jest w bajtach -
                # bez tego przeliczenia bufor byl 1000x mniejszy, niz zamierzony
                availableMemory = deviceData['availableMemory'] * 1000,
                batteryCapacity = deviceData['batteryCapacity'],
                radioOffPowerConsumption = deviceData['radioOffPowerConsumption'],
                sendingPowerConsumption = deviceData['sendingPowerConsumption'],
                receivingPowerConsumption = deviceData['receivingPowerConsumption'],
                radioRange = deviceData['radioRange'],
                scanInterval = deviceData['scanInterval'],
                scanDuration = deviceData['scanDuration'],
                advertisingInterval = deviceData['advertisingInterval'],
                transferSpeed = deviceData['transferSpeed'],
                routePoints = routeJson['route'],
                packets = [],
                verticeNumber=0,
                edgePosition=0,
                lowPriorityTokensThreshold=self.lowPriorityTokensThreshold,
                lastMetDevicesSize=self.lastMetDevicesSize,
                lastMetGroupsSize=self.lastMetGroupsSize,
                receivedRegisterSize=self.receivedRegisterSize,
                losesEnergy=deviceData.get('losesEnergy', True),
            )

            ID = 1
            for packet in ownMessages:
                packet.ID = ID
                ID += 1
            device.nextPacketID = ID  # pierwsze wolne ID dla pakietow tworzonych pozniej przez to urzadzenie

            # rejestrujemy "pierwsze wersje" wiadomosci (indywidualnych i grupowych) na potrzeby metryk
            # dostarczania. Liczby czlonkow grup NIE liczymy tutaj - w tym miejscu petli self.devices
            # moze jeszcze nie zawierac wszystkich urzadzen (patrz _countGroupMembers, liczone leniwie)
            for packet in ownMessages:
                if not packet.isRecipientGroup:
                    self._messageAvailableFrom[(packet.senderAddress, packet.ID)] = packet.availableFrom
                else:
                    self._groupMessageAvailableFrom[(packet.senderAddress, packet.ID)] = packet.availableFrom
                    self._groupMessageTargetGroup[(packet.senderAddress, packet.ID)] = packet.recipientAddress

            # wlasne wiadomosci urzadzenia nie trafiaja od razu do packets (to omijaloby limit pamieci -
            # patrz admitScheduledMessages) - czekaja w scheduledPackets do swojego availableFrom
            device.scheduledPackets = ownMessages

            self.devices[device.address] = device


    #moves all devices to locations which they reach after time slice
    def moveAll(self, timeStep):
        for device in self.devices.values():
            device.move(timeStep)


    #dla kazdego urzadzenia przenosi z scheduledPackets do packets te jego wlasne wiadomosci, ktore wlasnie
    #staly sie dostepne (patrz Device.admitScheduledMessages). To jest "siec bezpieczenstwa" wywolywana raz
    #na krok symulacji (najlepiej przed exchangeMessages) - dla urzadzen, ktore w tym kroku nie mialy
    #zadnego kontaktu, nic innego nie zdazylo w miedzyczasie zajac ich pamieci, wiec sprawdzenie "z
    #opoznieniem" nie jest niesprawiedliwe. Urzadzenia, ktore MAJA kontakt w tym kroku, dostaja wlasna,
    #dokladniejsza proba sprawdzenia w exchangeMessages (patrz tam) - dokladnie w chwili kontaktu, zanim
    #ten kontakt zacznie zajmowac ich pamiec
    def admitScheduledMessages(self, currentTime):
        for device in self.devices.values():
            device.admitScheduledMessages(currentTime, self.checkEvictionFeasibilityBeforeRemoving)

    #Sprzata po komunikacji na urzadzeniach z devices (pakiety z availableFrom > currentTime traktuje jak
    #nieistniejace). Dla kazdego z nich usuwa:
    #1. duplikaty, czyli pakiety o tym samym senderAddress i ID - zostaje ten z najwieksza liczba tokenow
    #   (przy remisie pierwszy na liscie). Etap 3 i sprayowanie (etap 4) strukturalnie nie moga juz
    #   wyprodukowac duplikatu (patrz hasPacket/hasReceived w selectPacketsToRequest/prepareRequestForAnotherDevice),
    #   ale faza optymalizacji (getOneTokenPackets) decyduje jednostronnie, bez zadania - w rzadkim, akceptowanym
    #   przypadku moze to doprowadzic do podwojnego dostarczenia tego samego pakietu jednotokenowego.
    #   To sprzatanie jest jedyna siatka bezpieczenstwa przed takim duplikatem i nie ma sensu ja usuwac,
    #   bo dziala w pamieci symulatora (zero kosztu energetycznego/czasowego)
    #2. pakiety zaadresowane indywidualnie, ktorych odbior potwierdza ktorykolwiek pakiet na urzadzeniu
    #   (patrz acknowledgePacket: acknowledgements to lista ID, a nadawca potwierdzanej wiadomosci to
    #   recipientAddress pakietu-nosnika). Potwierdzenia zbieramy przed usuwaniem czegokolwiek, wiec licza sie
    #   tez te niesione przez pakiety, ktore za chwile zostana usuniete (lancuch potwierdzen, duplikaty)
    #Po drodze odnotowuje (na potrzeby metryk) pierwsze dostarczenie wiadomosci do jej adresata i pierwsze
    #dotarcie potwierdzenia "do domu", czyli do urzadzenia, ktore oryginalnie wyslalo potwierdzana wiadomosc
    def cleanupAfterCommunication(self, currentTime, devices):
        for device in devices:
            availablePackets = [packet for packet in device.packets if packet.availableFrom <= currentTime]

            acknowledgedSenderAndID = set()
            for packet in availablePackets:
                if not packet.isRecipientGroup:
                    for acknowledgedID in packet.acknowledgements:
                        acknowledgedSenderAndID.add((packet.recipientAddress, acknowledgedID))

                        # potwierdzenie dotarlo do celu tylko gdy nosnik jest juz u adresata potwierdzenia (nadawcy oryginalnej wiadomosci)
                        if packet.recipientAddress == device.address:
                            self._acknowledgedAt.setdefault((device.address, acknowledgedID), currentTime)

                # dostarczenie wlasciwej wiadomosci (nie samego nosnika potwierdzenia) do jej adresata
                if (not packet.isRecipientGroup and packet.recipientAddress == device.address
                        and packet.senderAddress != device.address and not packet.isAcknowledgementCarrier()):
                    self._deliveredAt.setdefault((packet.senderAddress, packet.ID), currentTime)

                # dostarczenie pakietu grupowego do pojedynczego czlonka grupy (nadawca sam juz je posiada,
                # wiec go nie liczymy). Gdy to byl ostatni brakujacy czlonek, odnotowujemy dostarczenie do CALEJ grupy
                if (packet.isRecipientGroup and packet.recipientAddress == device.groupAddress
                        and packet.senderAddress != device.address):
                    key = (packet.senderAddress, packet.ID)
                    receivedBy = self._groupMessageReceivedBy.setdefault(key, set())
                    if device.address not in receivedBy:
                        receivedBy.add(device.address)
                        if len(receivedBy) >= self._countGroupMessageTargets(packet.senderAddress, packet.recipientAddress):
                            self._groupMessageDeliveredToAllAt.setdefault(key, currentTime)

            packetToKeep = {}
            for packet in availablePackets:
                key = (packet.senderAddress, packet.ID)
                if key not in packetToKeep or packet.tokensAmount > packetToKeep[key].tokensAmount:
                    packetToKeep[key] = packet

            for packet in availablePackets:
                key = (packet.senderAddress, packet.ID)
                isDuplicate = packetToKeep[key] is not packet
                isAcknowledged = not packet.isRecipientGroup and key in acknowledgedSenderAndID
                if isDuplicate or isAcknowledged:
                    device.removePacket(packet)


    #Kazde urzadzenie odbiera do packetsPerDevice pakietow dostarczonych do siebie (indywidualnych i grupowych,
    #ze wspolnej puli), zaczynajac od tych z najmniejsza liczba tokenow. Odebrany pakiet indywidualny jest
    #potwierdzany, a potem (tak jak pakiet grupowy) usuwany i odnotowywany w rejestrze odebranych urzadzenia
    #(patrz Device.recordReceived), zeby nie wnioskowac o niego ponownie. Czyste nosniki potwierdzen licza sie
    #do limitu, ale nie sa potwierdzane, zeby nie tworzyc niekonczacej sie historii potwierdzen. Pakiety wyslane
    #przez samo urzadzenie (np. do jego wlasnej grupy) nie sa przez nie odbierane. packetsPerDevice=None oznacza brak limitu
    def receiveAndAcknowledge(self, currentTime, packetsPerDevice):
        for device in self.devices.values():
            deliveredPackets = [packet for packet in device.packets
                                 if packet.availableFrom <= currentTime
                                 and packet.senderAddress != device.address
                                 and ((not packet.isRecipientGroup and packet.recipientAddress == device.address)
                                      or (packet.isRecipientGroup and packet.recipientAddress == device.groupAddress))]
            deliveredPackets.sort(key=lambda packet: packet.tokensAmount)

            for packet in deliveredPackets[:packetsPerDevice]:
                if not packet.isRecipientGroup and not packet.isAcknowledgementCarrier():
                    self.acknowledgePacket(device, packet.senderAddress, packet.ID, currentTime)

                # acknowledgePacket moglo (robiac miejsce na nowy nosnik potwierdzenia) eksmitowac pakiet
                # niskopriorytetowy z device.packets - w tym mozliwe, ze wlasnie TEN packet (albo inny,
                # wciaz czekajacy dalej w tej samej partii deliveredPackets). Wiadomosc i tak zostala juz
                # dostarczona (trafila do deliveredPackets), wiec nadal odnotowujemy jej odebranie - po
                # prostu nie usuwamy jej drugi raz, jesli juz jej tam nie ma
                if packet in device.packets:
                    device.removePacket(packet)
                device.recordReceived(packet.senderAddress, packet.ID)


    #jak receiveAndAcknowledge, ale bez limitu - kazde urzadzenie odbiera wszystkie dostarczone do siebie lub swojej grupy pakiety
    def receiveAllAndAcknowledge(self, currentTime):
        self.receiveAndAcknowledge(currentTime, None)


    #dopisuje potwierdzenie (ID odebranego pakietu) do pierwszego pakietu, ktory device wyslalo do senderAddress
    #i ktory pomiesci jeszcze 3 bajty potwierdzenia. Doklejenie jest mozliwe tylko do pakietu, ktory nie byl
    #jeszcze rozsiany (tokensAmount == initialMessageTokens) - jesli takiego nie ma, tworzy nowy pakiet bez
    #treści (length=0), sluzacy wylacznie do przeniesienia potwierdzenia (taki nosnik ma od razu pelna liczbe tokenow).
    #Nowy nosnik przechodzi przez addPacketIfMemoryAvailable (ten sam mechanizm przyjmowania/eksmisji, co pakiety
    #otrzymywane od innych urzadzen) - jesli nie ma miejsca nawet po probie eksmisji, potwierdzenie przepada
    def acknowledgePacket(self, device, senderAddress, deliveredPacketID, currentTime):
        for packet in device.packets:
            if (not packet.isRecipientGroup
                    and packet.recipientAddress == senderAddress
                    and packet.senderAddress == device.address
                    and packet.availableFrom <= currentTime
                    and packet.tokensAmount == self.initialMessageTokens
                    and packet.getTransmissionLength() + 3 <= self.packetLengthLimit):
                packet.acknowledgements.append(deliveredPacketID)
                return

        device.addPacketIfMemoryAvailable(Packet(
            senderAddress=device.address,
            recipientAddress=senderAddress,
            isRecipientGroup=False,
            availableFrom=currentTime,
            tokensAmount=self.initialMessageTokens,
            ID=device.allocatePacketID(),
            acknowledgements=[deliveredPacketID],
            length=0,
        ), currentTime, True, self.checkEvictionFeasibilityBeforeRemoving)


    def calculateDistanceBetweenDevices(self, device1, device2):
        device1Coordinates = device1.getCoordinates()
        device2Coordinates = device2.getCoordinates()
        distance = math.hypot(device2Coordinates[0] - device1Coordinates[0], device2Coordinates[1] - device1Coordinates[1])
        return distance


    def calculateDistanceBetweenDevicesAfterTime(self, device1, device2, timeForMoving):
        # pobieram ich lokalizacje, zby potem moc je cofnac
        advertiserVerticeNumber = device1.verticeNumber
        advertiserEdgePosition = device1.edgePosition

        scannerVerticeNumber = device2.verticeNumber
        scannerEdgePosition = device2.edgePosition


        # przesuwam oba urzadzenia zeby sprawdzic, czy w tym momencie beda w zasiegu
        device1.move(timeForMoving)
        device2.move(timeForMoving)

        # ta funkcja po prostu sprawdza, czy są w zasięgu będąc na swoich aktualnych pozycjach

        distance = self.calculateDistanceBetweenDevices(device1, device2)

        # przywracam obu urzadzeniom pozycje wyjsciowa, bo przeciez nie chcialem ich przesuwac, a jedynie sprawdzic czy beda w zasiegu
        device1.verticeNumber = advertiserVerticeNumber
        device1.edgePosition = advertiserEdgePosition

        # to samo dla scanner
        device2.verticeNumber = scannerVerticeNumber
        device2.edgePosition = scannerEdgePosition

        return distance


    def areDevicesInRangeAfterTime(self, device1, device2, timeForMoving):
        radioRange = min(device1.radioRange, device2.radioRange)
        if self.calculateDistanceBetweenDevicesAfterTime(device1, device2, timeForMoving) > radioRange:
            return False
        return True


    #jak device.getCoordinatesAfterTime(elapsedTime), ale pamieta juz policzone wyniki w cache (slowniku
    #przekazanym przez wywolujacego, klucz: (adres urzadzenia, elapsedTime)). Uzywane wylacznie w
    #getSortedContactMoments: tam ten sam advertiser jest sprawdzany w tej samej chwili wzgledem wielu
    #roznych scannerow, wiec bez cache jego pozycja byla liczona od nowa (N-1) razy z identycznym wynikiem.
    #Wynik jest dokladnie taki sam jak bez cache - to tylko unikniecie powtarzania identycznych obliczen
    def _cachedCoordinatesAfterTime(self, device, elapsedTime, cache):
        key = (device.address, elapsedTime)
        coordinates = cache.get(key)
        if coordinates is None:
            coordinates = device.getCoordinatesAfterTime(elapsedTime)
            cache[key] = coordinates
        return coordinates


    def getSortedContactMoments(self, timeStart, timeEnd):
        contactMoments = []
        stepSeconds = (timeEnd - timeStart) / 1000.0
        # OPTYMALIZACJA (bez wplywu na wynik): dla ustalonego advertisera sekwencja chwil rozgloszenia
        # zalezy tylko od niego (nie od scannera), wiec jego pozycja w danej chwili byla dotychczas liczona
        # od nowa dla kazdego z (N-1) mozliwych scannerow, zawsze z identycznym wynikiem. Ten slownik
        # pamieta juz policzone pozycje na caly czas trwania tej funkcji (jeden krok symulacji) - patrz
        # _cachedCoordinatesAfterTime. Tworzony od nowa przy kazdym wywolaniu, zeby nie trzymac nieaktualnych
        # pozycji miedzy krokami (devices przemieszczaja sie miedzy wywolaniami przez moveAll)
        positionCache = {}
        for advertiser in self.devices.values():  # advertiser
            for scanner in self.devices.values():  # scanner
                if advertiser is scanner:
                    continue

                # OPTYMALIZACJA (bez wplywu na wynik): dwa urzadzenia nie moga zblizac sie do siebie szybciej,
                # niz suma ich predkosci (advertiser.speed + scanner.speed) - to maksimum nieosiagalne dla
                # zadnej trasy, bo najszybsze mozliwe zblizanie to ruch po linii prostej, prosto na siebie.
                # Jesli wiec nawet przy tym najlepszym mozliwym tempie (maxPossibleClosingDistance) para nie
                # zdolalaby wejsc w zasieg w czasie calego kroku (timeEnd - timeStart), to ZADNA pojedyncza
                # chwila rozgloszenia w tym kroku tez nie moze dac kontaktu - caly ponizszy blok (petla "while"
                # po wszystkich chwilach rozgloszenia) jest dla tej pary bezpiecznie pomijany.
                # To jest dowod matematyczny (nierownosc trojkata), a nie przyblizenie - wynik funkcji
                # pozostaje dokladnie taki sam, zmienia sie tylko to, ile pracy trzeba wykonac, by go uzyskac.
                currentDistance = self.calculateDistanceBetweenDevices(advertiser, scanner)
                maxPossibleClosingDistance = (advertiser.speed + scanner.speed) * stepSeconds
                radioRange = min(advertiser.radioRange, scanner.radioRange)
                if currentDistance - maxPossibleClosingDistance > radioRange:
                    continue

                advertisementTime = advertiser.getFirstAdvertisementTimeAfter(
                    timeStart)  # od time_start, wliczajac ten moment

                while advertisementTime < timeEnd:  # przedzial otwarty

                    if scanner.isTimeInScanningWindows(
                            advertisementTime):  # ta funkcja w device sprawdza, czy trafilismy na moment, kiedy trwa skanowanie

                        elapsedTime = advertisementTime - timeStart
                        advertiserCoordinates = self._cachedCoordinatesAfterTime(advertiser, elapsedTime, positionCache)
                        scannerCoordinates = self._cachedCoordinatesAfterTime(scanner, elapsedTime, positionCache)
                        distanceWhenAdvertisement = math.hypot(scannerCoordinates[0] - advertiserCoordinates[0],
                                                                scannerCoordinates[1] - advertiserCoordinates[1])

                        # distanceWhenAdvertisement jest dodawany po to, zeby posortowac po nim rosnaco i przyjmuje, ze jesli dwa urzadzenia maja advertisement w tym samym momencie, to wygrywa ten blizej
                        if distanceWhenAdvertisement <= radioRange:
                            contactMoments.append((advertisementTime, distanceWhenAdvertisement, advertiser, scanner))

                    advertisementTime += advertiser.advertisingInterval

        # sortuje najpierw po advertisementTime rosnaco a jesli sa dwa takie same, to po distanceWhenAdvertisement rosnaco
        contactMoments.sort(key=lambda contactMoment: (contactMoment[0], contactMoment[1]))
        return contactMoments


    def calculateTransmissionTime(self, device1, device2, length):
        transmissionSpeed = min(device1.transferSpeed, device2.transferSpeed)
        return length / transmissionSpeed


    #dolicza koszt energetyczny jednostronnej transmisji: sender placi sendingPowerConsumption,
    #receiver placi receivingPowerConsumption, oba za durationMs (w milisekundach). Odtwarza tez liczbe
    #faktycznie przeslanych bajtow (durationMs * predkosc) i dolicza ja do bytesSent/bytesReceived -
    #to dokladna odwrotnosc calculateTransmissionTime (dlugosc / predkosc = czas), wiec round() tylko
    #usuwa znikomy szum zmiennoprzecinkowy z tej odwrotnej operacji, odtwarzajac oryginalna (calkowita) dlugosc
    def chargeTransmissionEnergy(self, sender, receiver, durationMs):
        durationSeconds = durationMs / 1000.0
        sender.consumedPower += durationSeconds * sender.sendingPowerConsumption
        receiver.consumedPower += durationSeconds * receiver.receivingPowerConsumption

        transmissionSpeed = min(sender.transferSpeed, receiver.transferSpeed)
        length = round(durationMs * transmissionSpeed)
        sender.bytesSent += length
        receiver.bytesReceived += length


    #dolicza do consumedPower danego urzadzenia koszt skanowania, rozglaszania i wylaczonego radia za czas,
    #jaki uplynal od jego lastEnergyUpdateTime do currentTime (nie caly krok na raz) - dzieki temu moze byc
    #wywolywana wielokrotnie w trakcie jednego kroku (patrz exchangeMessages, ktore wywoluje to dla kazdego
    #kontaktu, zanim sprawdzi hasRunOutOfEnergy), a koszt bazowy jest wtedy na biezaco uwzgledniany w kazdym
    #momencie kontaktu, a nie tylko na koncu/poczatku calego kroku. Bezpieczna do wielokrotnego wywolania -
    #kazde wywolanie dolicza tylko przyrost od ostatniego razu. Urzadzenie juz wylaczone (patrz
    #shutDownDevicesWithoutEnergy) ma radio calkowicie wygaszone - nie nalicza nic dalej
    def _accrueBaselineEnergy(self, device, currentTime):
        elapsedSeconds = (currentTime - device.lastEnergyUpdateTime) / 1000.0
        device.lastEnergyUpdateTime = currentTime
        if elapsedSeconds <= 0:
            return
        if self.shutDownDevicesWithoutEnergy and device.hasRunOutOfEnergy():
            return

        scanFraction = device.scanDuration / device.scanInterval

        scanCost = scanFraction * elapsedSeconds * device.receivingPowerConsumption
        advertisementCount = elapsedSeconds / (device.advertisingInterval / 1000.0)
        advertisingCost = advertisementCount * device.singleAdvertisingConsumption
        radioOffCost = (1.0 - scanFraction) * elapsedSeconds * device.radioOffPowerConsumption

        device.consumedPower += scanCost + advertisingCost + radioOffCost


    #dolicza koszt bazowy (patrz _accrueBaselineEnergy) kazdemu urzadzeniu do currentTime - "siec
    #bezpieczenstwa" wywolywana raz na krok symulacji z application.py, zeby nadrobic urzadzenia, ktore
    #w tym kroku nie mialy zadnego kontaktu (i tak nie zostaly jeszcze doliczone przez exchangeMessages)
    def updateEnergyMetrics(self, currentTime):
        for device in self.devices.values():
            self._accrueBaselineEnergy(device, currentTime)


    #zwraca {adres urzadzenia: consumedPower} dla wszystkich urzadzen - zuzycie energii skumulowane od t=0, w uAh
    def getPowerConsumption(self):
        return {address: device.consumedPower for address, device in self.devices.items()}


    #dla kazdego urzadzenia: (faktyczne consumedPower od t=0) - (consumedPower, jakie by bylo, gdyby caly
    #czas od t=0 do currentTime radio bylo wylaczone, czyli liczone wylacznie jako radioOffPowerConsumption).
    #Izoluje w ten sposob koszt energetyczny samego dzialania protokolu (skanowanie/rozglaszanie/transmisje)
    #od kosztu bazowego, ktory i tak zostalby poniesiony. Baseline liczony tak samo (w sekundach), jak
    #updateEnergyMetrics liczy radioOffCost, zeby obie wielkosci byly ze soba porownywalne
    def _communicationEnergyCosts(self, currentTime):
        elapsedSeconds = currentTime / 1000.0
        return [
            device.consumedPower - device.radioOffPowerConsumption * elapsedSeconds
            for device in self.devices.values()
        ]


    #srednie (po wszystkich urzadzeniach) zuzycie energii przeznaczonej na komunikacje (w uAh) od t=0 -
    #patrz _communicationEnergyCosts
    def getAverageCommunicationEnergyCost(self, currentTime):
        costs = self._communicationEnergyCosts(currentTime)
        if not costs:
            return 0.0
        return sum(costs) / len(costs)


    #wariancja zuzycia energii przeznaczonej na komunikacje (patrz getAverageCommunicationEnergyCost) po
    #wszystkich urzadzeniach (populacyjna - liczona po wszystkich, nie po probie)
    def getCommunicationEnergyCostVariance(self, currentTime):
        costs = self._communicationEnergyCosts(currentTime)
        if not costs:
            return 0.0
        average = sum(costs) / len(costs)
        return sum((cost - average) ** 2 for cost in costs) / len(costs)


    #srednia (po wszystkich urzadzeniach) liczba bajtow wyslanych/odebranych od t=0 - prostsza, mniej
    #"naciagana" alternatywa/dopelnienie metryk energetycznych (patrz Device.bytesSent/bytesReceived,
    #Simulation.chargeTransmissionEnergy)
    def getAverageBytesSent(self):
        if not self.devices:
            return 0.0
        return sum(device.bytesSent for device in self.devices.values()) / len(self.devices)


    #wariancja liczby bajtow wyslanych (patrz getAverageBytesSent) po wszystkich urzadzeniach
    #(populacyjna - liczona po wszystkich, nie po probie)
    def getBytesSentVariance(self):
        if not self.devices:
            return 0.0
        values = [device.bytesSent for device in self.devices.values()]
        average = sum(values) / len(values)
        return sum((value - average) ** 2 for value in values) / len(values)


    #jak getAverageBytesSent, ale dla bajtow odebranych
    def getAverageBytesReceived(self):
        if not self.devices:
            return 0.0
        return sum(device.bytesReceived for device in self.devices.values()) / len(self.devices)


    #jak getBytesSentVariance, ale dla bajtow odebranych
    def getBytesReceivedVariance(self):
        if not self.devices:
            return 0.0
        values = [device.bytesReceived for device in self.devices.values()]
        average = sum(values) / len(values)
        return sum((value - average) ** 2 for value in values) / len(values)


    #odsetek (0.0-1.0) urzadzen, ktore juz wyczerpaly baterie (Device.hasRunOutOfEnergy). Sama wartosc ma
    #sens tylko, gdy shutDownDevicesWithoutEnergy=True - inaczej wyczerpanie baterii nie ma zadnych
    #konsekwencji (patrz metrics.py, ktore z tego powodu wypisuje ta metryke tylko wtedy warunkowo)
    def getDeadDeviceRatio(self):
        if not self.devices:
            return 0.0
        deadCount = sum(1 for device in self.devices.values() if device.hasRunOutOfEnergy())
        return deadCount / len(self.devices)


    #liczba wiadomosci indywidualnych, ktore sa juz dostepne (availableFrom <= currentTime) - mianownik
    #wspolczynnikow dostarczenia indywidualnego
    def _countAvailableIndividualMessages(self, currentTime):
        return sum(1 for availableFrom in self._messageAvailableFrom.values() if availableFrom <= currentTime)


    #(liczba dostarczonych wiadomosci indywidualnych) / (liczba juz dostepnych wiadomosci indywidualnych).
    #Kazda wiadomosc liczy sie najwyzej raz, niezaleznie od liczby kopii/ponownych dostarczen
    def getIndividualDeliveryRatio(self, currentTime):
        availableCount = self._countAvailableIndividualMessages(currentTime)
        if availableCount == 0:
            return 0.0
        return len(self._deliveredAt) / availableCount


    #jak getIndividualDeliveryRatio, ale liczy tylko te wiadomosci, dla ktorych potwierdzenie odbioru
    #wrocilo do nadawcy
    def getIndividualConfirmedDeliveryRatio(self, currentTime):
        availableCount = self._countAvailableIndividualMessages(currentTime)
        if availableCount == 0:
            return 0.0
        return len(self._acknowledgedAt) / availableCount


    #czas (w ms), jaki kazda juz dostepna wiadomosc indywidualna spedzila dotychczas w sieci: od momentu
    #gdy stala sie dostepna (availableFrom) do jej pierwszego dostarczenia (jesli juz dostarczona) albo do
    #currentTime (jesli jeszcze nie - czas wciaz rosnie) - patrz getAverageIndividualTimeInNetwork/
    #getIndividualTimeInNetworkVariance
    def _individualTimeInNetworkDurations(self, currentTime):
        return [
            self._deliveredAt.get(key, currentTime) - availableFrom
            for key, availableFrom in self._messageAvailableFrom.items()
            if availableFrom <= currentTime
        ]


    #sredni czas (w ms), jaki kazda juz dostepna wiadomosc indywidualna spedzila dotychczas w sieci.
    #W przeciwienstwie do getAverageIndividualDeliveryTime liczy WSZYSTKIE juz dostepne wiadomosci, nie
    #tylko dostarczone - ma wiec sens liczony na biezaco, w trakcie trwania symulacji
    def getAverageIndividualTimeInNetwork(self, currentTime):
        durations = self._individualTimeInNetworkDurations(currentTime)
        if not durations:
            return 0.0
        return sum(durations) / len(durations)


    #wariancja czasu w sieci (patrz getAverageIndividualTimeInNetwork) po wszystkich juz dostepnych
    #wiadomosciach indywidualnych (populacyjna - liczona po wszystkich, nie po probie)
    def getIndividualTimeInNetworkVariance(self, currentTime):
        durations = self._individualTimeInNetworkDurations(currentTime)
        if not durations:
            return 0.0
        average = sum(durations) / len(durations)
        return sum((duration - average) ** 2 for duration in durations) / len(durations)


    #sredni czas (w ms), jaki zajelo dostarczenie wiadomosci indywidualnej - od momentu gdy stala sie
    #dostepna (availableFrom) do momentu jej pierwszego dostarczenia do adresata. Liczony tylko dla
    #wiadomosci, ktore juz zostaly dostarczone, wiec ma sens dopiero na koniec symulacji (patrz metrics.py) -
    #w jej trakcie wiadomosci wciaz w drodze sa tu po prostu niewidoczne, co moze dawac zwodniczo niski wynik
    def getAverageIndividualDeliveryTime(self):
        if not self._deliveredAt:
            return 0.0
        totalTime = sum(deliveredTime - self._messageAvailableFrom[key] for key, deliveredTime in self._deliveredAt.items())
        return totalTime / len(self._deliveredAt)


    #liczba urzadzen z danym groupAddress - cache, bo self.devices sie nie zmienia po addDevicesFromFile
    def _countGroupMembers(self, groupAddress):
        if groupAddress not in self._groupMemberCountCache:
            self._groupMemberCountCache[groupAddress] = sum(
                1 for device in self.devices.values() if device.groupAddress == groupAddress)
        return self._groupMemberCountCache[groupAddress]


    #liczba czlonkow grupy groupAddress, do ktorych senderAddress faktycznie musi dostarczyc wiadomosc -
    #bez samego nadawcy, jesli jest czlonkiem tej grupy (on juz posiada to, co sam wyslal)
    def _countGroupMessageTargets(self, senderAddress, groupAddress):
        total = self._countGroupMembers(groupAddress)
        senderDevice = self.devices.get(senderAddress)
        if senderDevice is not None and senderDevice.groupAddress == groupAddress:
            total -= 1
        return total


    #liczba wiadomosci grupowych, ktore sa juz dostepne (availableFrom <= currentTime) - mianownik
    #getGroupDeliveryRatio i podstawa getAverageGroupReachRatio
    def _countAvailableGroupMessages(self, currentTime):
        return sum(1 for availableFrom in self._groupMessageAvailableFrom.values() if availableFrom <= currentTime)


    #(liczba pakietow grupowych, ktore dotarly do WSZYSTKICH czlonkow swojej grupy) / (liczba pakietow
    #grupowych, ktore sa juz dostepne). Analogicznie do getIndividualDeliveryRatio, ale caly pakiet liczy sie jako
    #dostarczony tylko wtedy, gdy dotarl do kazdego adresata z grupy, nie tylko jednego
    def getGroupDeliveryRatio(self, currentTime):
        availableCount = self._countAvailableGroupMessages(currentTime)
        if availableCount == 0:
            return 0.0
        return len(self._groupMessageDeliveredToAllAt) / availableCount


    #dla kazdego juz dostepnego pakietu grupowego procent czlonkow jego grupy (0.0-1.0), do ktorych
    #dotychczas dotarl - patrz getAverageGroupReachRatio/getGroupReachRatioVariance
    def _groupReachRatios(self, currentTime):
        reachRatios = []
        for key, availableFrom in self._groupMessageAvailableFrom.items():
            if availableFrom > currentTime:
                continue

            senderAddress, _ = key
            targetCount = self._countGroupMessageTargets(senderAddress, self._groupMessageTargetGroup[key])
            if targetCount == 0:
                reachRatios.append(1.0)  # nie ma adresatow poza nadawca - formalnie w pelni dostarczone
                continue

            reachedCount = len(self._groupMessageReceivedBy.get(key, ()))
            reachRatios.append(reachedCount / targetCount)
        return reachRatios


    #dla kazdego juz dostepnego pakietu grupowego liczy procent czlonkow jego grupy (0.0-1.0), do ktorych
    #dotychczas dotarl, a nastepnie zwraca srednia z tych wartosci po wszystkich takich pakietach
    def getAverageGroupReachRatio(self, currentTime):
        reachRatios = self._groupReachRatios(currentTime)
        if not reachRatios:
            return 0.0
        return sum(reachRatios) / len(reachRatios)


    #wariancja procentu czlonkow grupy osiagnietego przez pakiet (patrz getAverageGroupReachRatio) po
    #wszystkich juz dostepnych pakietach grupowych (populacyjna - liczona po wszystkich, nie po probie)
    def getGroupReachRatioVariance(self, currentTime):
        reachRatios = self._groupReachRatios(currentTime)
        if not reachRatios:
            return 0.0
        average = sum(reachRatios) / len(reachRatios)
        return sum((ratio - average) ** 2 for ratio in reachRatios) / len(reachRatios)


    #zajetosc pamieci (0.0-1.0) kazdego urzadzenia w chwili currentTime: (pojemnosc - wolna pamiec) / pojemnosc.
    #Wolna pamiec (getAvailableMemory) uwzglednia zarowno pakiety faktycznie przechowywane, jak i pamiec
    #zarezerwowana na trwajaca wymiane (patrz Device.consumeMemory/freeMemory)
    def _getMemoryUsageRatios(self, currentTime):
        return [
            (device.availableMemory - device.getAvailableMemory(currentTime)) / device.availableMemory
            for device in self.devices.values()
        ]


    #srednia zajetosc pamieci (0.0-1.0) po wszystkich urzadzeniach
    def getAverageMemoryUsage(self, currentTime):
        usageRatios = self._getMemoryUsageRatios(currentTime)
        if not usageRatios:
            return 0.0
        return sum(usageRatios) / len(usageRatios)


    #wariancja zajetosci pamieci po wszystkich urzadzeniach (populacyjna, bo liczymy po calej populacji
    #urzadzen w symulacji, a nie po probie)
    def getMemoryUsageVariance(self, currentTime):
        usageRatios = self._getMemoryUsageRatios(currentTime)
        if not usageRatios:
            return 0.0
        average = sum(usageRatios) / len(usageRatios)
        return sum((usage - average) ** 2 for usage in usageRatios) / len(usageRatios)


    #odsetek (0.0-1.0) urzadzen, ktorych pamiec jest zajeta w ponad highUsageThreshold (domyslnie 90%)
    def getHighMemoryUsageDeviceRatio(self, currentTime, highUsageThreshold=0.9):
        usageRatios = self._getMemoryUsageRatios(currentTime)
        if not usageRatios:
            return 0.0
        highUsageCount = sum(1 for usage in usageRatios if usage > highUsageThreshold)
        return highUsageCount / len(usageRatios)


    #MTU (patrz self.packetLengthLimit): pakiet zlozony z naglowka (headerSize bajtow) i listy rekordow
    #o stalym rozmiarze recordSize kazdy nigdy nie moze dzielic rekordu - jesli caly rekord by sie nie
    #zmiescil, jest w calosci odkladany na nastepna okazje komunikacyjna (tu: po prostu nie trafia do
    #listy/liczby wyslanej w tej turze - pozostaje do ponownego rozpatrzenia przy kolejnym kontakcie)
    def maxRecordsUnderMtu(self, headerSize, recordSize):
        return max(0, (self.packetLengthLimit - headerSize) // recordSize)


    #jak maxRecordsUnderMtu, ale od razu obcina podana liste rekordow (zachowujac jej dotychczasowa
    #kolejnosc/priorytetyzacje - obcinane sa te na koncu listy)
    def capRecordsToMtu(self, records, headerSize, recordSize):
        return records[:self.maxRecordsUnderMtu(headerSize, recordSize)]


    #jak capRecordsToMtu, ale gdy mamy tylko liczbe rekordow (np. info packet, ktory nie niesie
    #faktycznej listy, tylko jej rozmiar - patrz getInfoPacketLength/getOneTokenInfoPacketLength)
    def capRecordCountToMtu(self, count, headerSize, recordSize):
        return min(count, self.maxRecordsUnderMtu(headerSize, recordSize))


    #uzywane tylko tam, gdzie transmisja nie jest poprzedzona wlasnym pakietem ofertowym/informacyjnym
    #niosacym juz 2-bajtowe pole packets_amount (np. przed pakietami jednotokenowymi w fazie optymalizacji) -
    #obie strony ogłaszają sobie wtedy 2-bajtowa liczbe pakietow, ktore zamierzaja wyslac - advertiser pierwszy, potem scanner
    def announceTransferCount(self, advertiser, scanner, currentTime):
        advertiserCountTime = self.calculateTransmissionTime(advertiser, scanner, 2)
        self.chargeTransmissionEnergy(advertiser, scanner, advertiserCountTime)
        currentTime += advertiserCountTime

        scannerCountTime = self.calculateTransmissionTime(advertiser, scanner, 2)
        self.chargeTransmissionEnergy(scanner, advertiser, scannerCountTime)
        currentTime += scannerCountTime

        return currentTime


    def transmitDirectPackets(self, sender, receiver, packetsAddressedToScanner, packetsAddressedToAdvertiser, currentTime, timeStart, isRemovingAllowed, removeFromSender=True):
        addressedToScannerPacketsCounter = 0
        addressedToAdvertiserPacketsCounter = 0
        i = 0
        while addressedToScannerPacketsCounter < len(
                packetsAddressedToScanner) or addressedToAdvertiserPacketsCounter < len(packetsAddressedToAdvertiser):

            # zrzut stanu do ew. wycofania (patrz nizej) - tylko consumedPower i bytesSent/bytesReceived
            # obu urzadzen (zwykle liczby, oba doliczane przez chargeTransmissionEnergy dla TEGO transferu).
            # Lista packets NIE jest tu kopiowana - addPacketIfMemoryAvailable zwraca (czyDodano,
            # eksmitowanePakiety), co pozwala wycofanie zrobic precyzyjnie (patrz nizej), bez kopiowania
            # czegokolwiek proporcjonalnego do liczby pakietow urzadzenia
            senderConsumedPowerSnapshot = sender.consumedPower
            receiverConsumedPowerSnapshot = receiver.consumedPower
            senderBytesSentSnapshot = sender.bytesSent
            senderBytesReceivedSnapshot = sender.bytesReceived
            receiverBytesSentSnapshot = receiver.bytesSent
            receiverBytesReceivedSnapshot = receiver.bytesReceived

            advertiserHasPacketLeft = addressedToScannerPacketsCounter < len(packetsAddressedToScanner)
            scannerHasPacketLeft = addressedToAdvertiserPacketsCounter < len(packetsAddressedToAdvertiser)

            # advertisers turn (o ile ma jeszcze co wyslac - jesli nie, ture przejmuje scanner, i odwrotnie)
            if (i % 2 == 0 and advertiserHasPacketLeft) or not scannerHasPacketLeft:
                packet = packetsAddressedToScanner[addressedToScannerPacketsCounter]
                transmissionTime = self.calculateTransmissionTime(sender, receiver, packet.getTransmissionLength())
                self.chargeTransmissionEnergy(sender, receiver, transmissionTime)  # sender wysyla do receiver
                currentTime += transmissionTime

                oldAvailableFrom = packet.availableFrom
                # funkcja ta: sprawdza, czy pakiet miesci sie w pamieci urzadzenia. Jesli tak, dodaje, jesli nie, probuje usunac pakiety ponizej limitu (chroniac te adresowane do sender/sender.groupAddress - patrz addPacketIfMemoryAvailable). Jesli nie przynosi to skutku, pakiet przepada. Po zakonczeniu aktualizuje zuzycie pamieci. Pakiet staje sie dostepny u odbiorcy od currentTime
                wasAdded, evicted = receiver.addPacketIfMemoryAvailable(packet, currentTime, isRemovingAllowed,
                                                     self.checkEvictionFeasibilityBeforeRemoving,
                                                     protectedAddress=sender.address, protectedGroupAddress=sender.groupAddress)
                addedToDevice, removedFromDevice, removedFromIndex = receiver, None, None

                # funkcja ta usuwa pakiet i aktualizuje zajetosc pamieci (pomijane, gdy nadawca ma zostac swoja kopia, np. przy sprayowaniu)
                if removeFromSender:
                    removedFromIndex = sender.packets.index(packet)  # patrz komentarz o wycofaniu nizej
                    sender.removePacket(packet)
                    removedFromDevice = sender

                addressedToScannerPacketsCounter += 1


            # scanners turn
            else:
                packet = packetsAddressedToAdvertiser[addressedToAdvertiserPacketsCounter]
                transmissionTime = self.calculateTransmissionTime(sender, receiver, packet.getTransmissionLength())
                self.chargeTransmissionEnergy(receiver, sender, transmissionTime)  # receiver wysyla do sender
                currentTime += transmissionTime

                oldAvailableFrom = packet.availableFrom
                wasAdded, evicted = sender.addPacketIfMemoryAvailable(packet, currentTime, isRemovingAllowed,
                                                   self.checkEvictionFeasibilityBeforeRemoving,
                                                   protectedAddress=receiver.address, protectedGroupAddress=receiver.groupAddress)
                addedToDevice, removedFromDevice, removedFromIndex = sender, None, None
                if removeFromSender:
                    removedFromIndex = receiver.packets.index(packet)  # patrz komentarz o wycofaniu nizej
                    receiver.removePacket(packet)
                    removedFromDevice = receiver

                addressedToAdvertiserPacketsCounter += 1

            # jezeli urzadzenia opuscily swoj zasieg, to wycofaj zmiany i zerwij petle (odejmuje timeStart,
            # bo to jest moment, w ktorym stoja urzadzenia). Przywracamy precyzyjnie tylko to, co ten blok
            # faktycznie zmienil - odwrotnosc kazdej z operacji wykonanych wyzej - a nie cala liste packets.
            # Eksmitowane/usuniete pakiety wracaja na SWOJA DOKLADNA, oryginalna pozycje (nie na koniec listy) -
            # w wielu miejscach kodu stabilne sortowanie po tokensAmount rozstrzyga remisy wg wzglednej
            # kolejnosci w packets, wiec jakakolwiek inna kolejnosc zmienia wynik symulacji, mimo ze zbior
            # pakietow jest ten sam
            if not self.areDevicesInRangeAfterTime(sender, receiver, currentTime - timeStart):
                if wasAdded:
                    addedToDevice.packets.remove(packet)
                    packet.availableFrom = oldAvailableFrom
                for index, evictedPacket in reversed(evicted):
                    addedToDevice.packets.insert(index, evictedPacket)
                if removedFromDevice is not None:
                    removedFromDevice.packets.insert(removedFromIndex, packet)
                sender.consumedPower = senderConsumedPowerSnapshot
                receiver.consumedPower = receiverConsumedPowerSnapshot
                sender.bytesSent = senderBytesSentSnapshot
                sender.bytesReceived = senderBytesReceivedSnapshot
                receiver.bytesSent = receiverBytesSentSnapshot
                receiver.bytesReceived = receiverBytesReceivedSnapshot
                break

            i += 1
        return currentTime


    #jak transmitDirectPackets, ale dla pakietow grupowych w (nowym) etapie 3 - te sa zawsze rozsiewane,
    #nawet do finalnego adresata: pakiet z tokensAmount > 1 NIE jest usuwany u nadawcy - nadawca zatrzymuje
    #ceil(tokensAmount/2), a do odbiorcy leci kopia z floor(tokensAmount/2) (analogicznie do fazy sprayowania).
    #Pakiet z tokensAmount == 1 nie da sie juz podzielic, wiec jest przekazywany w calosci i usuwany u nadawcy
    def transmitDirectGroupPackets(self, sender, receiver, packetsAddressedToScanner, packetsAddressedToAdvertiser, currentTime, timeStart):
        addressedToScannerPacketsCounter = 0
        addressedToAdvertiserPacketsCounter = 0
        i = 0
        while addressedToScannerPacketsCounter < len(
                packetsAddressedToScanner) or addressedToAdvertiserPacketsCounter < len(packetsAddressedToAdvertiser):

            # zrzut stanu do ew. wycofania (patrz nizej) - tylko consumedPower i bytesSent/bytesReceived
            # obu urzadzen (zwykle liczby, oba doliczane przez chargeTransmissionEnergy dla TEGO transferu).
            # Lista packets NIE jest tu kopiowana - addPacketIfMemoryAvailable zwraca (czyDodano,
            # eksmitowanePakiety), co pozwala wycofanie zrobic precyzyjnie (patrz nizej), bez kopiowania
            # czegokolwiek proporcjonalnego do liczby pakietow urzadzenia
            senderConsumedPowerSnapshot = sender.consumedPower
            receiverConsumedPowerSnapshot = receiver.consumedPower
            senderBytesSentSnapshot = sender.bytesSent
            senderBytesReceivedSnapshot = sender.bytesReceived
            receiverBytesSentSnapshot = receiver.bytesSent
            receiverBytesReceivedSnapshot = receiver.bytesReceived

            # dokladnie jedno z (oldAvailableFrom, oldTokensAmount) zostanie ustawione nizej, w zaleznosci
            # od tego, czy pakiet byl w calosci przekazany, czy podzielony - rollback sprawdza, ktore
            oldAvailableFrom = None
            oldTokensAmount = None
            removedFromDevice = None
            removedFromIndex = None

            advertiserHasPacketLeft = addressedToScannerPacketsCounter < len(packetsAddressedToScanner)
            scannerHasPacketLeft = addressedToAdvertiserPacketsCounter < len(packetsAddressedToAdvertiser)

            # advertisers turn (o ile ma jeszcze co wyslac - jesli nie, ture przejmuje scanner, i odwrotnie)
            if (i % 2 == 0 and advertiserHasPacketLeft) or not scannerHasPacketLeft:
                packet = packetsAddressedToScanner[addressedToScannerPacketsCounter]
                transmissionTime = self.calculateTransmissionTime(sender, receiver, packet.getTransmissionLength())
                self.chargeTransmissionEnergy(sender, receiver, transmissionTime)  # sender wysyla do receiver
                currentTime += transmissionTime

                if packet.tokensAmount > 1:
                    packetCopy = copy.deepcopy(packet)
                    packetCopy.tokensAmount = math.floor(packet.tokensAmount / 2)
                    oldTokensAmount = packet.tokensAmount
                    packet.tokensAmount = math.ceil(packet.tokensAmount / 2)  # zostaje u nadawcy, nie usuwamy
                    wasAdded, evicted = receiver.addPacketIfMemoryAvailable(packetCopy, currentTime, True,
                                                         self.checkEvictionFeasibilityBeforeRemoving,
                                                         protectedAddress=sender.address, protectedGroupAddress=sender.groupAddress)
                    addedPacket, addedToDevice = packetCopy, receiver
                else:
                    oldAvailableFrom = packet.availableFrom
                    wasAdded, evicted = receiver.addPacketIfMemoryAvailable(packet, currentTime, True,
                                                         self.checkEvictionFeasibilityBeforeRemoving,
                                                         protectedAddress=sender.address, protectedGroupAddress=sender.groupAddress)
                    addedPacket, addedToDevice = packet, receiver
                    removedFromIndex = sender.packets.index(packet)  # patrz komentarz o wycofaniu nizej
                    sender.removePacket(packet)
                    removedFromDevice = sender

                addressedToScannerPacketsCounter += 1


            # scanners turn
            else:
                packet = packetsAddressedToAdvertiser[addressedToAdvertiserPacketsCounter]
                transmissionTime = self.calculateTransmissionTime(sender, receiver, packet.getTransmissionLength())
                self.chargeTransmissionEnergy(receiver, sender, transmissionTime)  # receiver wysyla do sender
                currentTime += transmissionTime

                if packet.tokensAmount > 1:
                    packetCopy = copy.deepcopy(packet)
                    packetCopy.tokensAmount = math.floor(packet.tokensAmount / 2)
                    oldTokensAmount = packet.tokensAmount
                    packet.tokensAmount = math.ceil(packet.tokensAmount / 2)  # zostaje u nadawcy (receiver), nie usuwamy
                    wasAdded, evicted = sender.addPacketIfMemoryAvailable(packetCopy, currentTime, True,
                                                       self.checkEvictionFeasibilityBeforeRemoving,
                                                       protectedAddress=receiver.address, protectedGroupAddress=receiver.groupAddress)
                    addedPacket, addedToDevice = packetCopy, sender
                else:
                    oldAvailableFrom = packet.availableFrom
                    wasAdded, evicted = sender.addPacketIfMemoryAvailable(packet, currentTime, True,
                                                       self.checkEvictionFeasibilityBeforeRemoving,
                                                       protectedAddress=receiver.address, protectedGroupAddress=receiver.groupAddress)
                    addedPacket, addedToDevice = packet, sender
                    removedFromIndex = receiver.packets.index(packet)  # patrz komentarz o wycofaniu nizej
                    receiver.removePacket(packet)
                    removedFromDevice = receiver

                addressedToAdvertiserPacketsCounter += 1

            # jezeli urzadzenia opuscily swoj zasieg, to wycofaj zmiany i zerwij petle (odejmuje timeStart,
            # bo to jest moment, w ktorym stoja urzadzenia). Przywracamy precyzyjnie tylko to, co ten blok
            # faktycznie zmienil - odwrotnosc kazdej z operacji wykonanych wyzej - a nie cala liste packets.
            # Eksmitowane/usuniete pakiety wracaja na SWOJA DOKLADNA, oryginalna pozycje (nie na koniec listy) -
            # w wielu miejscach kodu stabilne sortowanie po tokensAmount rozstrzyga remisy wg wzglednej
            # kolejnosci w packets, wiec jakakolwiek inna kolejnosc zmienia wynik symulacji, mimo ze zbior
            # pakietow jest ten sam
            if not self.areDevicesInRangeAfterTime(sender, receiver, currentTime - timeStart):
                if wasAdded:
                    addedToDevice.packets.remove(addedPacket)
                    if oldAvailableFrom is not None:
                        addedPacket.availableFrom = oldAvailableFrom
                for index, evictedPacket in reversed(evicted):
                    addedToDevice.packets.insert(index, evictedPacket)
                if oldTokensAmount is not None:
                    packet.tokensAmount = oldTokensAmount  # oryginal zostal u nadawcy - odwroc podzial
                if removedFromDevice is not None:
                    removedFromDevice.packets.insert(removedFromIndex, packet)
                sender.consumedPower = senderConsumedPowerSnapshot
                receiver.consumedPower = receiverConsumedPowerSnapshot
                sender.bytesSent = senderBytesSentSnapshot
                sender.bytesReceived = senderBytesReceivedSnapshot
                receiver.bytesSent = receiverBytesSentSnapshot
                receiver.bytesReceived = receiverBytesReceivedSnapshot
                break

            i += 1
        return currentTime


    #etap 3 (oferta): advertiser i scanner naprzemian ogłaszają sobie liste wlasnych pakietow zaadresowanych
    #do drugiej strony (getOfferedPackets decyduje, czy indywidualnie, czy grupowo), advertiser pierwszy.
    #Kazda otrzymana oferta zajmuje pamiec odbiorcy od razu po przyjsciu - zostaje zwolniona pozniej, w
    #buildDirectRequests, gdy posluzy do zbudowania zadania. Koszt transmisji (czas/energia) jest
    #naliczany niezaleznie od wyniku (bajty i tak zostaly wyslane w eter), ale oferty, dla ktorej odbiorca
    #nie ma miejsca, nie da sie przyjac - traktujemy ja wowczas jak pusta (konsekwentnie z addPacketIfMemoryAvailable,
    #gdzie pakiet bez miejsca po prostu przepada) i nie rezerwujemy dla niej pamieci. Zwraca rowniez
    #rozmiary obu (faktycznie przyjetych) ofert w bajtach, potrzebne pozniej do ich zwolnienia
    def exchangeDirectOffers(self, advertiser, scanner, currentTime, getOfferedPackets):
        offerFromAdvertiser = self.capRecordsToMtu(getOfferedPackets(advertiser, scanner, currentTime), 2, 9)
        offerFromAdvertiserSize = len(offerFromAdvertiser) * 9 + 2  # 2 bajty nagłówka + po 9 na pakiet (3 sender + 3 size + 3 id)
        advertiserOfferTime = self.calculateTransmissionTime(advertiser, scanner, offerFromAdvertiserSize)
        self.chargeTransmissionEnergy(advertiser, scanner, advertiserOfferTime)
        currentTime += advertiserOfferTime
        if scanner.getAvailableMemory(currentTime) >= offerFromAdvertiserSize:
            scanner.consumeMemory(offerFromAdvertiserSize)
        else:
            offerFromAdvertiser, offerFromAdvertiserSize = [], 0

        offerFromScanner = self.capRecordsToMtu(getOfferedPackets(scanner, advertiser, currentTime), 2, 9)
        offerFromScannerSize = len(offerFromScanner) * 9 + 2
        scannerOfferTime = self.calculateTransmissionTime(advertiser, scanner, offerFromScannerSize)
        self.chargeTransmissionEnergy(scanner, advertiser, scannerOfferTime)
        currentTime += scannerOfferTime
        if advertiser.getAvailableMemory(currentTime) >= offerFromScannerSize:
            advertiser.consumeMemory(offerFromScannerSize)
        else:
            offerFromScanner, offerFromScannerSize = [], 0

        return currentTime, offerFromAdvertiser, offerFromAdvertiserSize, offerFromScanner, offerFromScannerSize


    #etap 3 (zadanie): advertiser najpierw zwalnia pamiec oferty scannera (offerFromScanner), bo nie jest
    #juz potrzebna, a dopiero potem - majac przez to prawdziwy obraz wolnej pamieci - analizuje, ktore
    #pakiety zazadac (wynikiem jest advertiserRequest, ktory po wyslaniu zajmuje pamiec scannera do czasu
    #wykorzystania w transmisji). Scanner analogicznie zwalnia i analizuje offerFromAdvertiser. Tak jak
    #oferta (patrz exchangeDirectOffers), zadanie, dla ktorego odbiorca nie ma miejsca, nie jest przyjmowane
    #(traktujemy je jak puste - nic nie zostanie na tej podstawie przeslane). prioritizeFewestTokens
    #przekazywane jest do Device.selectPacketsToRequest (patrz tam)
    def buildDirectRequests(self, advertiser, scanner, currentTime, offerFromAdvertiser, offerFromAdvertiserSize,
                             offerFromScanner, offerFromScannerSize, prioritizeFewestTokens):
        advertiser.freeMemory(offerFromScannerSize)
        advertiserRequest = self.capRecordsToMtu(
            advertiser.selectPacketsToRequest(offerFromScanner, advertiser.getAvailableMemory(currentTime),
                                               prioritizeFewestTokens), 2, 6)
        advertiserRequestSize = len(advertiserRequest) * 6 + 2
        advertiserRequestTime = self.calculateTransmissionTime(advertiser, scanner, advertiserRequestSize)
        self.chargeTransmissionEnergy(advertiser, scanner, advertiserRequestTime)
        currentTime += advertiserRequestTime
        if scanner.getAvailableMemory(currentTime) >= advertiserRequestSize:
            scanner.consumeMemory(advertiserRequestSize)
        else:
            advertiserRequest, advertiserRequestSize = [], 0

        scanner.freeMemory(offerFromAdvertiserSize)
        scannerRequest = self.capRecordsToMtu(
            scanner.selectPacketsToRequest(offerFromAdvertiser, scanner.getAvailableMemory(currentTime),
                                            prioritizeFewestTokens), 2, 6)
        scannerRequestSize = len(scannerRequest) * 6 + 2
        scannerRequestTime = self.calculateTransmissionTime(advertiser, scanner, scannerRequestSize)
        self.chargeTransmissionEnergy(scanner, advertiser, scannerRequestTime)
        currentTime += scannerRequestTime
        if advertiser.getAvailableMemory(currentTime) >= scannerRequestSize:
            advertiser.consumeMemory(scannerRequestSize)
        else:
            scannerRequest, scannerRequestSize = [], 0

        return currentTime, advertiserRequest, advertiserRequestSize, scannerRequest, scannerRequestSize


    # wykonuje cala komunikacje, ktora rozpoczyna sie w aktualnej turze, tj. pomiedzy timeStart, a timeEnd (przedzial ")" otwarty)
    def exchangeMessages(self, timeStart, timeStep):
        # na potrzeby tej metody najlepiej wbudowac w klase device metode getPacketWithMaxTokens, zwracającą token z największą liczbą pakietów i usuwającą go z packets w tym device

        contactMoments = self.getSortedContactMoments(timeStart, timeStart + timeStep)

        for contactMoment in contactMoments:
            timeContactStarted = contactMoment[0]
            advertiser = contactMoment[2]
            scanner = contactMoment[3]

            # wlasne wiadomosci obu urzadzen, ktore staly sie dostepne do tego kontaktu (ale jeszcze nie byly
            # sprawdzone przy innym kontakcie tego urzadzenia w tym samym kroku), musza wejsc do pamieci
            # WLASNIE TERAZ, zanim ten kontakt zacznie ja zajmowac - w przeciwnym razie wiadomosc konkurowalaby
            # o miejsce z kontaktami, ktore chronologicznie nastapily po jej availableFrom, ale zostaly
            # przetworzone wczesniej (bo admitScheduledMessages wywolywane tylko raz na krok sprawdzaloby ja
            # zbyt pozno - po wszystkich kontaktach calego kroku, a nie dokladnie w momencie jej dostepnosci).
            # chronimy pakiety adresowane do partnera tego kontaktu (i jego grupy) przed eksmisja - inaczej
            # moglaby zgubic cos, co i tak za chwile zostanie mu poprawnie dostarczone w tym samym kontakcie
            advertiser.admitScheduledMessages(timeContactStarted, self.checkEvictionFeasibilityBeforeRemoving,
                                               protectedAddress=scanner.address, protectedGroupAddress=scanner.groupAddress)
            scanner.admitScheduledMessages(timeContactStarted, self.checkEvictionFeasibilityBeforeRemoving,
                                            protectedAddress=advertiser.address, protectedGroupAddress=advertiser.groupAddress)

            # koszt bazowy (skanowanie/rozglaszanie/radio wylaczone) musi byc doliczony do TEGO kontaktu,
            # zanim sprawdzimy hasRunOutOfEnergy - inaczej sprawdzenie korzystaloby ze stanu energii z
            # konca poprzedniego kroku, a nie z aktualnego momentu (patrz _accrueBaselineEnergy)
            self._accrueBaselineEnergy(advertiser, timeContactStarted)
            self._accrueBaselineEnergy(scanner, timeContactStarted)

            # jesli flaga jest wlaczona, a ktoremukolwiek z urzadzen zabraklo energii, to w ogole nie moze
            # sie komunikowac - pomijamy caly kontakt (ruch urzadzenia, patrz moveAll, nie jest tym dotkniety)
            if self.shutDownDevicesWithoutEnergy and (advertiser.hasRunOutOfEnergy() or scanner.hasRunOutOfEnergy()):
                self.cleanupAfterCommunication(timeContactStarted, [advertiser, scanner])
                continue

            currentTime = timeContactStarted  # przechowuje czas biezacy w procesie przesylania
            # pakiet inicjujacy: 6 bajtow (address+groupAddress) wysyla advertiser, potem 6 bajtow odpowiada scanner
            advertiserInitTime = self.calculateTransmissionTime(advertiser, scanner, 6)
            self.chargeTransmissionEnergy(advertiser, scanner, advertiserInitTime)
            currentTime += advertiserInitTime

            scannerInitTime = self.calculateTransmissionTime(advertiser, scanner, 6)
            self.chargeTransmissionEnergy(scanner, advertiser, scannerInitTime)
            currentTime += scannerInitTime

            # jesli ktores z urzadzen jest zajete inna komunikacja, pomijamy ten kontakt w calosci
            if not (advertiser.busyUntil < timeContactStarted and scanner.busyUntil < timeContactStarted):
                self.cleanupAfterCommunication(currentTime, [advertiser, scanner])
                continue

            advertiser.recordMeeting(scanner)
            scanner.recordMeeting(advertiser)

            # ETAP 3a: bezposrednie dostarczanie indywidualne (oferta -> zadanie -> transmisja)
            currentTime, offerFromAdvertiser, offerFromAdvertiserSize, offerFromScanner, offerFromScannerSize = \
                self.exchangeDirectOffers(advertiser, scanner, currentTime,
                                           lambda device, peer, time: device.getPacketsAddressedTo(peer.address, time))
            # jezeli opuscily zasieg, zwalniamy to, co zostalo zarezerwowane powyzej, i zakanczamy transmisje
            if not self.areDevicesInRangeAfterTime(advertiser, scanner, currentTime - timeStart):
                scanner.freeMemory(offerFromAdvertiserSize)
                advertiser.freeMemory(offerFromScannerSize)
                advertiser.busyUntil = currentTime
                scanner.busyUntil = currentTime
                self.cleanupAfterCommunication(currentTime, [advertiser, scanner])
                continue

            currentTime, advertiserRequest, advertiserRequestSize, scannerRequest, scannerRequestSize = \
                self.buildDirectRequests(advertiser, scanner, currentTime, offerFromAdvertiser, offerFromAdvertiserSize,
                                          offerFromScanner, offerFromScannerSize, prioritizeFewestTokens=False)
            if not self.areDevicesInRangeAfterTime(advertiser, scanner, currentTime - timeStart):
                scanner.freeMemory(advertiserRequestSize)
                advertiser.freeMemory(scannerRequestSize)
                advertiser.busyUntil = currentTime
                scanner.busyUntil = currentTime
                self.cleanupAfterCommunication(currentTime, [advertiser, scanner])
                continue

            # zadanie (advertiserRequest/scannerRequest) juz okresla dokladna liczbe i tozsamosc pakietow do wyslania,
            # wiec dodatkowe ogloszenie liczby pakietow jest zbedne
            currentTime = self.transmitDirectPackets(advertiser, scanner, scannerRequest, advertiserRequest,
                                                      currentTime, timeStart, True)
            # zadania zostaly wykorzystane (lub transmisja przerwana zasiegiem) - zwalniamy ich pamiec niezaleznie od wyniku
            scanner.freeMemory(advertiserRequestSize)
            advertiser.freeMemory(scannerRequestSize)
            # jezeli opuscily zasieg, zakoncz cala transmisje
            if not self.areDevicesInRangeAfterTime(advertiser, scanner, currentTime - timeStart):
                advertiser.busyUntil = currentTime
                scanner.busyUntil = currentTime
                self.cleanupAfterCommunication(currentTime, [advertiser, scanner])
                continue

            # ETAP 3b: bezposrednie dostarczanie grupowe (oferta -> zadanie -> transmisja), rozsiewane
            # (nawet do finalnego adresata, patrz transmitDirectGroupPackets), od najmniejszej liczby tokenow
            currentTime, groupOfferFromAdvertiser, groupOfferFromAdvertiserSize, groupOfferFromScanner, groupOfferFromScannerSize = \
                self.exchangeDirectOffers(advertiser, scanner, currentTime,
                                           lambda device, peer, time: device.getPacketsAddressedToGroup(peer.groupAddress, time))
            if not self.areDevicesInRangeAfterTime(advertiser, scanner, currentTime - timeStart):
                scanner.freeMemory(groupOfferFromAdvertiserSize)
                advertiser.freeMemory(groupOfferFromScannerSize)
                advertiser.busyUntil = currentTime
                scanner.busyUntil = currentTime
                self.cleanupAfterCommunication(currentTime, [advertiser, scanner])
                continue

            currentTime, advertiserGroupRequest, advertiserGroupRequestSize, scannerGroupRequest, scannerGroupRequestSize = \
                self.buildDirectRequests(advertiser, scanner, currentTime, groupOfferFromAdvertiser, groupOfferFromAdvertiserSize,
                                          groupOfferFromScanner, groupOfferFromScannerSize, prioritizeFewestTokens=True)
            if not self.areDevicesInRangeAfterTime(advertiser, scanner, currentTime - timeStart):
                scanner.freeMemory(advertiserGroupRequestSize)
                advertiser.freeMemory(scannerGroupRequestSize)
                advertiser.busyUntil = currentTime
                scanner.busyUntil = currentTime
                self.cleanupAfterCommunication(currentTime, [advertiser, scanner])
                continue

            # jak wyzej - zadanie grupowe juz okresla dokladna liczbe pakietow, ogloszenie jest zbedne
            currentTime = self.transmitDirectGroupPackets(advertiser, scanner, scannerGroupRequest, advertiserGroupRequest,
                                                           currentTime, timeStart)
            scanner.freeMemory(advertiserGroupRequestSize)
            advertiser.freeMemory(scannerGroupRequestSize)
            # jezeli opuscily zasieg, zakoncz cala transmisje
            if not self.areDevicesInRangeAfterTime(advertiser, scanner, currentTime - timeStart):
                advertiser.busyUntil = currentTime
                scanner.busyUntil = currentTime
                self.cleanupAfterCommunication(currentTime, [advertiser, scanner])
                continue

            # teraz faza spraying
            # wymiana pakietow informujacych
            advertiserInfoPacketLengthInBytes = self.capRecordCountToMtu(
                advertiser.getInfoPacketLength(currentTime, scanner), 2, 9) * 9 + 2  # zlicza tylko pakiety z tokensAmount > 1 przenoszone przez advertisera, nie licząc tych, które ma dla siebie albo ktore adresuje bezposrednio do scannera (te obsluzyl juz etap 3); pakiety z jednym tokenem maja wlasny, osobny pakiet informujacy w fazie optymalizacji
            advertiserInfoTime = self.calculateTransmissionTime(advertiser, scanner, advertiserInfoPacketLengthInBytes)  # jest to info packet od advertisera do scannera
            self.chargeTransmissionEnergy(advertiser, scanner, advertiserInfoTime)
            currentTime += advertiserInfoTime

            scannerInfoPacketLengthInBytes = self.capRecordCountToMtu(
                scanner.getInfoPacketLength(currentTime, advertiser), 2, 9) * 9 + 2  # 2 bajty na nagłowek i po 9 na info o jednym pakiecie: 3 na senderAddress, 3 na rozmiar i 3 na id
            scannerInfoTime = self.calculateTransmissionTime(advertiser, scanner, scannerInfoPacketLengthInBytes)
            self.chargeTransmissionEnergy(scanner, advertiser, scannerInfoTime)
            currentTime += scannerInfoTime

            # wymiana pakietow z żądaniami wymaga wiedzy, które pakiety wezmie. Nie musi symulowac przekazania, bo symulator ma pelnie wiedzy
            advertiserRequest = self.capRecordsToMtu(
                scanner.prepareRequestForAnotherDevice(advertiser.getAvailableMemory(currentTime), currentTime, advertiser),
                2, 6)  # wybiera pakiety od tego z najwieksza liczba tokenow dopoki sie zmieszcza w pamieci advertisera, takze te grupowe
            scannerRequest = self.capRecordsToMtu(
                advertiser.prepareRequestForAnotherDevice(scanner.getAvailableMemory(currentTime), currentTime, scanner),
                2, 6)  # żądanie pakietów które będą przesłane dla scannera

            advertiserRequestLenInBytes = len(advertiserRequest) * 6 + 2
            scannerRequestLenInBytes = len(scannerRequest) * 6 + 2

            # wniosek nazywa pakiety nadchodzace do swojego autora, wiec jest wysylany przez niego: advertiser pierwszy
            advertiserRequestTime = self.calculateTransmissionTime(advertiser, scanner, advertiserRequestLenInBytes)
            self.chargeTransmissionEnergy(advertiser, scanner, advertiserRequestTime)
            currentTime += advertiserRequestTime

            scannerRequestTime = self.calculateTransmissionTime(advertiser, scanner, scannerRequestLenInBytes)
            self.chargeTransmissionEnergy(scanner, advertiser, scannerRequestTime)
            currentTime += scannerRequestTime

            # jezeli opuscily zasieg, zakoncz cala transmisje
            if not self.areDevicesInRangeAfterTime(advertiser, scanner, currentTime - timeStart):
                advertiser.busyUntil = currentTime
                scanner.busyUntil = currentTime
                self.cleanupAfterCommunication(currentTime, [advertiser, scanner])
                continue

            # zamienic availableMemory w device na reservedMemory i to bedzie pole na te pakiety, a zajetosc oblicza sie getAvailableMemory()

            if advertiser.getAvailableMemory(currentTime) >= scannerInfoPacketLengthInBytes + scannerRequestLenInBytes and scanner.getAvailableMemory(currentTime) >= advertiserInfoPacketLengthInBytes + advertiserRequestLenInBytes:
                # trzeba zajac zarowno dlugosc requestu o pakiety jak i odpowiedzi, bo request bedzie uzywany w pozniejszej fazie
                advertiser.consumeMemory(scannerInfoPacketLengthInBytes + scannerRequestLenInBytes)
                scanner.consumeMemory(advertiserInfoPacketLengthInBytes + advertiserRequestLenInBytes)

                # te przygotowane pakiety trzeba powydzielac tokeny przez 2 i zrobic kopie i posprayowac
                # (scannerRequest to pakiety advertisera przeznaczone dla scannera, advertiserRequest odwrotnie)
                packetsAddressedToScanner = copy.deepcopy(scannerRequest)
                packetsAddressedToAdvertiser = copy.deepcopy(advertiserRequest)

                for packet in chain(advertiserRequest, scannerRequest):
                    packet.tokensAmount = math.ceil(packet.tokensAmount / 2)

                for packet in chain(packetsAddressedToScanner, packetsAddressedToAdvertiser):
                    packet.tokensAmount = math.floor(packet.tokensAmount / 2)

                # removeFromSender=False, bo oryginaly (advertiserRequest/scannerRequest) juz zostaly zmniejszone
                # do ceil(tokensAmount/2) i maja zostac u swojego wlasciciela - wysylamy tylko te skopiowane kopie
                currentTime = self.transmitDirectPackets(advertiser, scanner, packetsAddressedToScanner,
                                                               packetsAddressedToAdvertiser, currentTime, timeStart, False,
                                                               removeFromSender=False)

                # pakiety informujace o prznoszonych pakietach jeszcze nie moga byc zapomniane, bo beda wykorzystane w koljnym kroku
                advertiser.freeMemory(scannerRequestLenInBytes)
                scanner.freeMemory(advertiserRequestLenInBytes)

                # jezeli dopiero w trakcie sprayowania opuscily zasieg, przerywamy transmisje i zwalniamy to,
                # co jeszcze zostalo zarezerwowane (czesc Info - Request zostalo juz zwolnione powyzej)
                if not self.areDevicesInRangeAfterTime(advertiser, scanner, currentTime - timeStart):
                    advertiser.freeMemory(scannerInfoPacketLengthInBytes)
                    scanner.freeMemory(advertiserInfoPacketLengthInBytes)
                    advertiser.busyUntil = currentTime
                    scanner.busyUntil = currentTime
                    self.cleanupAfterCommunication(currentTime, [advertiser, scanner])
                    continue

            elif (advertiser.getAvailableMemory(currentTime) < scannerInfoPacketLengthInBytes + scannerRequestLenInBytes or
                scanner.getAvailableMemory(currentTime) < advertiserInfoPacketLengthInBytes + advertiserRequestLenInBytes or
                not self.areDevicesInRangeAfterTime(advertiser, scanner, currentTime - timeStart)):
                # do tego bloku trafiamy tylko gdy powyzszy warunek na starcie byl niespelniony,
                # wiec nic jeszcze nie zostalo zarezerwowane i nie ma czego zwalniac
                advertiser.busyUntil = currentTime
                scanner.busyUntil = currentTime
                self.cleanupAfterCommunication(currentTime, [advertiser, scanner])
                continue

            # faza optymalizacji: wymiana tablic ostatnio widzianych urzadzen/grup (patrz recordMeeting/getOneTokenPackets) -
            # cala faza jest samodzielna (rezerwuje i zwalnia tylko wlasna pamiec, wlasne wczesne wyjscia maja juz
            # swoj cleanup), wiec self.enableOptimizationPhase pozwala ja w calosci pominac
            if self.enableOptimizationPhase:
                # bez capRecordsToMtu/capRecordCountToMtu - lastMetDevicesSize/lastMetGroupsSize sa parametrami
                # konfiguracyjnymi urzadzenia, dobieranymi tak, by ich suma nigdy nie przekroczyla MTU (patrz self.packetLengthLimit)
                advertiserOptimizingPacketSize = (len(advertiser.lastMetDevices) + len(
                    advertiser.lastMetGroups)) * 3 + 7  # 3 bytes per record, 7-byte header
                scannerOptimizingPacketSize = (len(scanner.lastMetDevices) + len(scanner.lastMetGroups)) * 3 + 7

                advertiserOptimizingTime = self.calculateTransmissionTime(advertiser, scanner, advertiserOptimizingPacketSize)
                self.chargeTransmissionEnergy(advertiser, scanner, advertiserOptimizingTime)
                currentTime += advertiserOptimizingTime

                scannerOptimizingTime = self.calculateTransmissionTime(advertiser, scanner, scannerOptimizingPacketSize)
                self.chargeTransmissionEnergy(scanner, advertiser, scannerOptimizingTime)
                currentTime += scannerOptimizingTime

                # jezeli opuscily zasieg, zakoncz cala transmisje
                if not self.areDevicesInRangeAfterTime(advertiser, scanner, currentTime - timeStart):
                    advertiser.busyUntil = currentTime
                    scanner.busyUntil = currentTime
                    self.cleanupAfterCommunication(currentTime, [advertiser, scanner])
                    continue

                if advertiser.getAvailableMemory(currentTime) >= scannerOptimizingPacketSize and scanner.getAvailableMemory(currentTime) >= advertiserOptimizingPacketSize:
                    advertiser.consumeMemory(scannerOptimizingPacketSize)
                    scanner.consumeMemory(advertiserOptimizingPacketSize)

                    # osobny pakiet informujacy, analogiczny do tego z fazy sprayowania (patrz advertiserInfoPacketLengthInBytes
                    # powyzej), ale ogloszajacy wylacznie pakiety z tokensAmount == 1 (patrz getOneTokenInfoPacketLength)
                    advertiserOneTokenInfoPacketLengthInBytes = self.capRecordCountToMtu(
                        advertiser.getOneTokenInfoPacketLength(currentTime, scanner), 2, 9) * 9 + 2
                    advertiserOneTokenInfoTime = self.calculateTransmissionTime(advertiser, scanner, advertiserOneTokenInfoPacketLengthInBytes)
                    self.chargeTransmissionEnergy(advertiser, scanner, advertiserOneTokenInfoTime)
                    currentTime += advertiserOneTokenInfoTime

                    scannerOneTokenInfoPacketLengthInBytes = self.capRecordCountToMtu(
                        scanner.getOneTokenInfoPacketLength(currentTime, advertiser), 2, 9) * 9 + 2
                    scannerOneTokenInfoTime = self.calculateTransmissionTime(advertiser, scanner, scannerOneTokenInfoPacketLengthInBytes)
                    self.chargeTransmissionEnergy(scanner, advertiser, scannerOneTokenInfoTime)
                    currentTime += scannerOneTokenInfoTime

                    # jezeli opuscily zasieg w trakcie wymiany tego pakietu, przerywamy i zwalniamy to, co juz zarezerwowane
                    if not self.areDevicesInRangeAfterTime(advertiser, scanner, currentTime - timeStart):
                        advertiser.freeMemory(scannerOptimizingPacketSize)
                        scanner.freeMemory(advertiserOptimizingPacketSize)
                        advertiser.busyUntil = currentTime
                        scanner.busyUntil = currentTime
                        self.cleanupAfterCommunication(currentTime, [advertiser, scanner])
                        continue

                    if advertiser.getAvailableMemory(currentTime) >= scannerOneTokenInfoPacketLengthInBytes and scanner.getAvailableMemory(currentTime) >= advertiserOneTokenInfoPacketLengthInBytes:
                        advertiser.consumeMemory(scannerOneTokenInfoPacketLengthInBytes)
                        scanner.consumeMemory(advertiserOneTokenInfoPacketLengthInBytes)

                        #tu są szykowane pakiety, dla których scanner ma wyższy stosunek (liczba wystąpień adresu w lastMetDevices)/(rozmiar lastMetDevices),
                        # a po nich (w jednej list) następują pakiety, dla których ma wyższy (liczba wystąpień adresu w lastMetGroups)/(rozmiar lastMetGroups)
                        # (pakiety, ktore druga strona juz posiada, sa pomijane wewnatrz getOneTokenPackets) - decyzja pozostaje
                        # jednostronna, pakiet informujacy powyzej jedynie uczciwie wlicza jej koszt transmisji
                        advertiserOneTokenPackets = advertiser.getOneTokenPackets(currentTime, scanner, self.useBufferOccupancyInOneTokenRatio)
                        scannerOneTokenPackets = scanner.getOneTokenPackets(currentTime, advertiser, self.useBufferOccupancyInOneTokenRatio)

                        currentTime = self.announceTransferCount(advertiser, scanner, currentTime)
                        currentTime = self.transmitDirectPackets(advertiser, scanner, advertiserOneTokenPackets,
                                                                       scannerOneTokenPackets, currentTime, timeStart, False)

                        advertiser.freeMemory(scannerOneTokenInfoPacketLengthInBytes)
                        scanner.freeMemory(advertiserOneTokenInfoPacketLengthInBytes)

                    # usuwanie tablic ostatnio widzianych
                    advertiser.freeMemory(scannerOptimizingPacketSize)
                    scanner.freeMemory(advertiserOptimizingPacketSize)

            # usuwanie pakietow z fazy sprayowania
            advertiser.freeMemory(scannerInfoPacketLengthInBytes)
            scanner.freeMemory(advertiserInfoPacketLengthInBytes)

            # na koncu ustawiam obu busy, zeby nie komunikowac sie z nimi do czasu zakonczenia
            advertiser.busyUntil = currentTime
            scanner.busyUntil = currentTime
            self.cleanupAfterCommunication(currentTime, [advertiser, scanner])


