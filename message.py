#message.py
class Message:
    def __init__(self,
                 senderAddress,
                 recipientAddress,
                 isRecipientGroup,
                 timeApppearing,
                 length
                 ):
        self.senderAddress = senderAddress
        self.recipientAddress = recipientAddress
        self.isRecipientGroup = isRecipientGroup
        self.timeAppearing = timeApppearing
        self.length = length