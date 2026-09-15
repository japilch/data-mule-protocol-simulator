#simulation.py
import copy
import math
from itertools import chain

from device import Device
from jsonUtils import readJsonFromFile
from packet import Packet


class Simulation:

    def __init__(self):
        #each device is stored under its address, name also can be a good option
        self.devices = {}
        # these variables are meant to be stored in config file in te future
        self.initialMessageTokens = 16
        self.packetLengthLimit = 4986 #14 bytes are used for packet header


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
                tokensAmount = message['tokensAmount'],
                ID = message['id'],
                acknowledgements = message['acknowledgements'],
                length = message['length']
            )

            groupedMessages[sender].append(packet)


        for deviceData in devicesJson:
            routeFilePath = deviceData['routeFilePath']
            routeJson = readJsonFromFile(routeFilePath)

            if deviceData['address'] not in groupedMessages:
                groupedMessages[deviceData['address']] = []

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
                scanInterval = deviceData['scanInterval'],
                scanDuration = deviceData['scanDuration'],
                advertisingInterval = deviceData['advertisingInterval'],
                transferSpeed = deviceData['transferSpeed'],
                routePoints = routeJson['route'],
                packets = groupedMessages[deviceData['address']],
                verticeNumber=0,
                edgePosition=0
            )

            device.sortPacketsByAvailabilityTime()
            ID = 1
            for packet in device.packets:
                packet.ID = ID
                ID += 1

            self.devices[device.address] = device


    #moves all devices to locations which they reach after time slice
    def moveAll(self, timeStep):
        for device in self.devices.values():
            device.move(timeStep)

    def getDeviceById(self, ID):
        return self.devices[ID]


    #1. Generowanie punktów kontaktu

    #timeStart to czas początku aktualnej tury
    #timeEnd to jej koniec

    # wiadomosci z liczba tokenow <= tego progu mozna usuwac jesli zajdzie potrzeba przyjecia nowej wiadomosci
    low_priority_tokens = 2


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

        returned = False
        # ta funkcja po prostu sprawdza, czy są w zasięgu będąc na swoich aktualnych pozycjach

        distance = self.calculateDistanceBetweenDevices(device1, device2)

        # przywracam obu urzadzeniom pozycje wyjsciowa, bo przeciez nie chcialem ich przesuwac, a jedynie sprawdzic czy beda w zasiegu
        device1.verticeNumber = advertiserVerticeNumber
        device1.edgePosition = advertiserEdgePosition

        # to samo dla scanner (...)

        return distance


    def areDevicesInRangeAfterTime(self, device1, device2, timeForMoving):
        radioRange = min(device1.radioRange, device2.radioRange)
        if self.calculateDistanceBetweenDevicesAfterTime(device1, device2, timeForMoving) > radioRange:
            return False
        return True


    def getSortedContactMoments(self, timeStart, timeEnd):
        contactMoments = []
        for advertiser in self.devices:  # advertiser
            for scanner in self.devices:  # scanner
                advertisementTime = advertiser.getFirstAdvertisementTimeAfter(
                    timeStart)  # od time_start, wliczajac ten moment

                while advertisementTime < timeEnd:  # przedzial otwarty

                    if scanner.isTimeInScanningWindows(
                            advertisementTime):  # ta funkcja w device sprawdza, czy trafilismy na moment, kiedy trwa skanowanie

                        if self.areDevicesInRangeAfterTime(advertiser, scanner, advertisementTime - timeStart):
                            # distanceWhenAdvertisement jest dodawany po to, zeby posortowac po nim rosnaco i przyjmuje, ze jesli dwa urzadzenia maja advertisement w tym samym momencie, to wygrywa ten blizej
                            distanceWhenAdvertisement = self.calculateDistanceBetweenDevicesAfterTime(advertiser, scanner, advertisementTime - timeStart)
                            contactMoments.append(advertisementTime, distanceWhenAdvertisement, advertiser, scanner)

                    advertisementTime += timeEnd

        contactMoments.sort  # sortuje najpierw po advertisementTime rosnaco a jesli sa dwa takie same, to po distanceWhenAdvertisement rosnaco


    def calculateTransmissionTime(self, device1, device2, length):
        transmissionSpeed = min(device1.transferSpeed, device2.transferSpeed)
        return length / transmissionSpeed


    def transmitDirectPackets(self, advertiser, scanner, packetsAddressedToScanner, packetsAddressedToAdvertiser, currentTime, timeStart):
        addressedToScannerPacketsCounter = 0
        addressedToAdvertiserPacketsCounter = 0
        i = 0
        while addressedToScannerPacketsCounter < len(
                packetsAddressedToScanner) or addressedToAdvertiserPacketsCounter < len(packetsAddressedToAdvertiser):

            # nieoptymalne rozwiazanie uzyte aby kod byl bardziej przejrzysty
            advertiserCopy = copy.deepCopy(advertiser)
            scannerCopy = copy.deepCopy(scanner)
            # advertisers turn
            if i % 2 == 0:
                packet = packetsAddressedToScanner[addressedToScannerPacketsCounter]
                currentTime += self.calculateTransmissionTime(advertiser, scanner, packet.getTransmissionLength())

                # funkcja ta: sprawdza, czy pakiet miesci sie w pamieci urzadzenia. Jesli tak, dodaje, jesli nie, probuje usunac pakiety ponizej limitu. Jesli nie przynosi to skutku, pakiet przepada. Po zakonczeniu aktualizuje zuzycie pamieci. Pakiet staje sie dostepny u odbiorcy od currentTime
                scanner.addPacketIfMemoryAvailable(packet, currentTime)

                # funkcja ta usuwa pakiet i aktualizuje zajetosc pamieci
                advertiser.removePacket(packet)

                addressedToScannerPacketsCounter += 1


            # scanners turn
            else:
                packet = packetsAddressedToAdvertiser[addressedToAdvertiserPacketsCounter]
                currentTime += self.calculateTransmissionTime(advertiser, scanner, packet.getTransmissionLength())
                advertiser.addPacketIfMemoryAvailable(packet, currentTime)
                scanner.removePacket(packet)

                addressedToAdvertiserPacketsCounter += 1

            # jezeli urzadzenia opuscily swoj zasieg, to wycofaj zmiany i zerwij petle
            if self.areDevicesInRangeAfterTime(advertiser, scanner,
                                          currentTime - timeStart) == False:  # odejmuje timeStart, bo to jest moment, w ktorym stoja urzadzenia
                advertiser = copy.deepCopy(advertiserCopy)
                scanner = copy.deepCopy(scannerCopy)
                break

            i += 1
        return currentTime


    # wykonuje cala komunikacje, ktora rozpoczyna sie w aktualnej turze, tj. pomiedzy timeStart, a timeEnd (przedzial ")" otwarty)
    def exchangeMessages(self, timeStart, timeStep):
        # na potrzeby tej metody najlepiej wbudowac w klase device metode getPacketWithMaxTokens, zwracającą token z największą liczbą pakietów i usuwającą go z packets w tym device

        contactMoments = self.getSortedContactMoments(timeStart, timeStart + timeStep)

        for contactMoment in contactMoments:
            timeContactStarted = contactMoment[0]
            advertiser = contactMoment[2]
            scanner = contactMoment[3]

            currentTime = timeContactStarted  # przechowuje czas biezacy w procesie przesylania
            # 12 bajtów na inicjację
            currentTime += self.calculateTransmissionTime(advertiser, scanner, 12)

            if (advertiser.busyUntil < timeContactStarted and scanner.busyUntil < timeContactStarted):

                # uporządkowane liczbą tokenów malejąco
                packetsAddressedToScanner = advertiser.getPacketsAddressedTo(scanner.address, currentTime)
                packetsAddressedToAdvertiser = scanner.getPacketsAddressedTo(advertiser.address, currentTime)

                currentTime = self.transmitDirectPackets(advertiser, scanner, packetsAddressedToScanner,
                                                               packetsAddressedToAdvertiser, currentTime)
                # jezeli opuscily zasieg, zakoncz cala transmisje
                if self.areDevicesInRangeAfterTime(advertiser, scanner, currentTime - timeStart) == False:
                    advertiser.busyUntil = currentTime
                    scanner.busyUntil = currentTime
                    continue

                packetsAddressedToScanner = advertiser.getPacketsAddressedToGroup(scanner.groupAddress, currentTime)
                packetsAddressedToAdvertiser = scanner.getPacketsAddressedToGroup(advertiser.groupAddress, currentTime)

                currentTime = self.transmitDirectPackets(advertiser, scanner, packetsAddressedToScanner,
                                                               packetsAddressedToAdvertiser, currentTime)
                # jezeli opuscily zasieg, zakoncz cala transmisje
                if self.areDevicesInRangeAfterTime(advertiser, scanner, currentTime - timeStart) == False:
                    advertiser.busyUntil = currentTime
                    scanner.busyUntil = currentTime
                    continue

                # teraz faza spraying
                # wymiana pakietow informujacych
                advertiserInfoPacketLengthInBytes = advertiser.getInfoPacketLength() * 9 + 2  # zlicza informację o wszystkich pakietach advertisera, nie licząc tych, które ma dla siebie
                currentTime += self.calculateTransmissionTime(advertiser, scanner,
                                                         advertiserInfoPacketLengthInBytes)  # jest to info packet od advertisera do scannera
                scannerInfoPacketLengthInBytes = scanner.getInfoPacketLength() * 9 + 2  # 2 bajty na nagłowek i po 9 na info o jednym pakiecie
                currentTime += self.calculateTransmissionTime(advertiser, scanner, scannerInfoPacketLengthInBytes)

                # wymiana pakietow z żądaniami wymaga wiedzy, które pakiety wezmie. Nie musi symulowac przekazania, bo symulator ma pelnie wiedzy
                advertiserRequest = scanner.prepareRequestForAnotherDevice(advertiser.getAvailableMemory(),
                                                                           currentTime)  # wybiera pakiety od tego z najwieksza liczba tokenow dopoki sie zmieszcza w pamieci advertisera, takze te grupowe
                scannerRequest = advertiser.prepareRequestForAnotherDevice(scanner.getAvailableMemory(),
                                                                           currentTime)  # żądanie pakietów które będą przesłane dla scannera

                advertiserRequestLenInBytes = len(advertiserRequest) * 6 + 2
                scannerRequestLenInBytes = len(scannerRequest) * 6 + 2

                currentTime += self.calculateTransmissionTime(advertiser, scanner,
                                                         advertiserRequestLenInBytes)  # 2 bajty na nagłowek i po 9 na info o jednym pakiecie
                currentTime += self.calculateTransmissionTime(advertiser, scanner, scannerRequestLenInBytes)

                # jezeli opuscily zasieg, zakoncz cala transmisje
                if self.areDevicesInRangeAfterTime(advertiser, scanner, currentTime - timeStart) == False:
                    advertiser.busyUntil = currentTime
                    scanner.busyUntil = currentTime
                    continue

                # zamienic availableMemory w device na reservedMemory i to bedzie pole na te pakiety, a zajetosc oblicza sie getAvailableMemory()

                if advertiser.getAvailableMemory() >= scannerInfoPacketLengthInBytes + scannerRequestLenInBytes and scanner.getAvailableMemory() >= advertiserInfoPacketLengthInBytes + advertiserRequestLenInBytes:
                    # trzeba zajac zarowno dlugosc requestu o pakiety jak i odpowiedzi, bo request bedzie uzywany w pozniejszej fazie
                    advertiser.consumeMemory(scannerInfoPacketLengthInBytes + scannerRequestLenInBytes)
                    scanner.consumeMemory(advertiserInfoPacketLengthInBytes + advertiserRequestLenInBytes)

                    # te przygotowane pakiety trzeba powydzielac tokeny przez 2 i zrobic kopie i posprayowac
                    packetsAddressedToScanner = copy.deepcopy(advertiserRequest)
                    packetsAddressedToAdvertiser = copy.deepcopy(scannerRequest)

                    for packet in chain(advertiserRequest, scannerRequest):
                        packet.tokensAmount = math.ceil(packet.tokensAmount / 2)

                    for packet in chain(packetsAddressedToScanner, packetsAddressedToAdvertiser):
                        packet.tokensAmount = math.floor(packet.tokensAmount / 2)

                    currentTime = self.transmitDirectPackets(advertiser, scanner, packetsAddressedToScanner,
                                                                   packetsAddressedToAdvertiser, currentTime)

                    # pakiety informujace o prznoszonych pakietach jeszcze nie moga byc zapomniane, bo beda wykorzystane w koljnym kroku
                    advertiser.freeMemory(scannerRequestLenInBytes)
                    scanner.freeMemory(advertiserRequestLenInBytes)

                if (advertiser.getAvailableMemory() < scannerInfoPacketLengthInBytes + scannerRequestLenInBytes or
                    scanner.getAvailableMemory() < advertiserInfoPacketLengthInBytes + advertiserRequestLenInBytes or
                    self.areDevicesInRangeAfterTime(advertiser, scanner, currentTime - timeStart) == False):

                    advertiser.freeMemory(scannerInfoPacketLengthInBytes + scannerRequestLenInBytes)
                    scanner.freeMemory(advertiserInfoPacketLengthInBytes + advertiserRequestLenInBytes)
                    advertiser.busyUntil = currentTime
                    scanner.busyUntil = currentTime
                    continue

            # teraz trzeba przygotowac odnotowywanie spotkan i pobieranie
            # pamietac ze w fazie wymiany pakietow z ofertami i zadaniami jesli ktorys nie ma miejsca na ten dluzszy, to faza nie moze zostac wykonana

            advertiserOptimizingPacketSize = (len(advertiser.lastMetDevices) + len(
                advertiser.lastMetGroups)) * 3 + 7  # 3 bytes per record, 7-byte header
            scannerOptimizingPacketSize = (len(advertiser.lastMetDevices) + len(advertiser.lastMetGroups)) * 3 + 7

            currentTime += self.calculateTransmissionTime(advertiser, scanner, advertiserOptimizingPacketSize)
            currentTime += self.calculateTransmissionTime(advertiser, scanner, scannerOptimizingPacketSize)

            # #wymiana pakietow informujacych
            # advertiserOneTokenRequest = advertiser.getOneTokenPacketLength()*9+2 #zlicza informację o pakietach advertisera z tokens = 1, nie licząc tych, które ma dla siebie
            # currentTime += calculateTransmissionTime(advertiser, scanner, advertiserOneTokenRequest)
            # scannerOneTokenRequest = scanner.getOneTokenPacketLength()*9+2 #2 bajty naglowka
            # currentTime += calculateTransmissionTime(advertiser, scanner, scannerOneTokenRequest)

            # jezeli opuscily zasieg, zakoncz cala transmisje
            if self.areDevicesInRangeAfterTime(advertiser, scanner, currentTime - timeStart) == False:
                advertiser.busyUntil = currentTime
                scanner.busyUntil = currentTime
                continue

            if advertiser.getAvailableMemory() >= scannerOptimizingPacketSize and scanner.getAvailableMemory() >= advertiserOptimizingPacketSize:
                advertiser.consumeMemory(scannerOptimizingPacketSize)
                scanner.consumeMemory(advertiserOptimizingPacketSize)

                advertiserOneTokenPackets = advertiser.getOneTokenPackets(currentTime)
                scannerOneTokenPackets = scanner.getOneTokenPackets(currentTime)

                currentTime = self.transmitDirectPackets(advertiser, scanner, advertiserOneTokenPackets,
                                                               scannerOneTokenPackets, currentTime)

                # usuwanie tablic ostatnio widzianych
                advertiser.consumeMemory(scannerOptimizingPacketSize)
                scanner.consumeMemory(advertiserOptimizingPacketSize)

            # usuwanie pakietow z fazy sprayowania
            advertiser.freeMemory(scannerInfoPacketLengthInBytes)
            scanner.freeMemory(advertiserInfoPacketLengthInBytes)

        # na koncu ustawiam obu busy, zeby nie komunikowac sie z nimi do czasu zakonczenia
        advertiser.busyUntil = currentTime
        scanner.busyUntil = currentTime


