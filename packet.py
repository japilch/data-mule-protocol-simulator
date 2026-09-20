#packet.py
class Packet:
    def __init__(self,
                 senderAddress,
                 recipientAddress,
                 isRecipientGroup,
                 availableFrom,
                 tokensAmount,
                 ID,
                 acknowledgements,
                 length
                 ):
        self.senderAddress = senderAddress
        self.recipientAddress = recipientAddress
        self.isRecipientGroup = isRecipientGroup
        self.availableFrom = availableFrom
        self.tokensAmount = tokensAmount
        #ID jest unikalne wśród pakietów nadanych przez tego samego nadawce, a nie wśród całości pakietów
        self.ID = ID
        self.acknowledgements = acknowledgements
        self.length = length

    def getTransmissionLength(self):
        return 3 + 3 + 1 + 3 + 2 + 1 + 3*len(self.acknowledgements) + 1 + self.length

    #pakiet bez tresci, sluzacy wylacznie do przeniesienia potwierdzen
    def isAcknowledgementCarrier(self):
        return self.length == 0 and len(self.acknowledgements) > 0