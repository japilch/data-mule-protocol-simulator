#packet.py
class Packet:
    def __init__(self,
                 senderAddress,
                 recipientAddress,
                 isRecipientGroup,
                 availableFrom,
                 tokensAmount,
                 id,
                 acknowledgements
                 ):
        self.senderAddress = senderAddress
        self.recipientAddress = recipientAddress
        self.isRecipientGroup = isRecipientGroup
        self.availableFrom = availableFrom
        self.tokensAmount = tokensAmount
        self.id = id
        self.acknowledgements = acknowledgements