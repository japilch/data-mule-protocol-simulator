"""A single packet carried through the network."""


class Packet:
    def __init__(self,
                 sender_address,
                 recipient_address,
                 is_recipient_group,
                 available_from,
                 tokens_amount,
                 packet_id,
                 acknowledgements,
                 length):
        self.sender_address = sender_address
        self.recipient_address = recipient_address
        self.is_recipient_group = is_recipient_group
        self.available_from = available_from
        self.tokens_amount = tokens_amount
        # unique only among packets of the same sender, not globally
        self.id = packet_id
        self.acknowledgements = acknowledgements
        self.length = length

    def get_transmission_length(self):
        return 3 + 3 + 1 + 3 + 2 + 1 + 3 * len(self.acknowledgements) + 1 + self.length

    def is_acknowledgement_carrier(self):
        """True for a packet with no payload that only carries acknowledgements."""
        return self.length == 0 and len(self.acknowledgements) > 0
